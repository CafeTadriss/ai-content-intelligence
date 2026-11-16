"""YouTube Data API v3 adapter.

The API key is only ever sent as a query parameter to the configured YouTube
base URL. It is never logged, included in error messages, or re-raised in
details that could reach the client.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import SecretStr

from app.core.errors import ProviderError
from app.providers.youtube.base import YouTubeChannel, YouTubeVideo

logger = logging.getLogger(__name__)

_VIDEO_CHUNK_SIZE = 50
_CHANNEL_CHUNK_SIZE = 50
_SEARCH_QUOTA_UNITS = 100
_READ_QUOTA_UNITS = 1
_DURATION_PATTERN = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)


def _iso_duration_to_seconds(value: str | None) -> int | None:
    if not value:
        return None
    match = _DURATION_PATTERN.match(value.strip())
    if match is None:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return days * 86_400 + hours * 3_600 + minutes * 60 + seconds


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _thumbnail(snippet: dict[str, Any]) -> str | None:
    thumbnails = snippet.get("thumbnails") or {}
    for size in ("maxres", "high", "medium", "standard", "default"):
        candidate = thumbnails.get(size) or {}
        if candidate.get("url"):
            return str(candidate["url"])
    return None


class YouTubeDataApiProvider:
    """Synchronous adapter for search, video and channel metadata reads."""

    name = "youtube_data_api"

    def __init__(
        self,
        api_key: SecretStr | str,
        base_url: str,
        timeout_seconds: float,
        proxy_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key if isinstance(api_key, SecretStr) else SecretStr(str(api_key))
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._proxy_url = proxy_url or ""
        self._client = client
        # ``last_quota_units`` describes the most recent public call.
        # ``quota_units_used`` is a monotonic estimate for the provider lifetime.
        self.last_quota_units = 0
        self.quota_units_used = 0

    # -- public contract ---------------------------------------------------

    def search_video_ids(
        self,
        query: str,
        *,
        order: str,
        max_results: int,
        published_after: datetime | None = None,
        relevance_language: str | None = None,
    ) -> list[str]:
        self.last_quota_units = 0
        params = {
            "part": "snippet",
            "type": "video",
            "q": query,
            "order": order,
            "maxResults": str(max_results),
        }
        if published_after is not None:
            params["publishedAfter"] = published_after.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if relevance_language:
            params["relevanceLanguage"] = relevance_language

        payload = self._request("/search", params)
        self.last_quota_units = _SEARCH_QUOTA_UNITS
        self.quota_units_used += _SEARCH_QUOTA_UNITS

        video_ids: list[str] = []
        seen: set[str] = set()
        for item in payload.get("items") or []:
            identifier = str((item.get("id") or {}).get("videoId") or "").strip()
            if not identifier or identifier in seen:
                continue
            seen.add(identifier)
            video_ids.append(identifier)
        return video_ids

    def get_videos(self, ids: list[str]) -> dict[str, YouTubeVideo]:
        self.last_quota_units = 0
        found: dict[str, YouTubeVideo] = {}
        for chunk in self._chunks(ids, _VIDEO_CHUNK_SIZE):
            payload = self._request(
                "/videos",
                {
                    "part": "snippet,contentDetails,statistics",
                    "id": ",".join(chunk),
                    "maxResults": str(len(chunk)),
                },
            )
            self.last_quota_units += _READ_QUOTA_UNITS
            self.quota_units_used += _READ_QUOTA_UNITS
            for item in payload.get("items") or []:
                video = self._video_from_item(item)
                if video is not None:
                    found[video.video_id] = video
        return found

    def get_channels(self, ids: list[str]) -> dict[str, YouTubeChannel]:
        self.last_quota_units = 0
        found: dict[str, YouTubeChannel] = {}
        for chunk in self._chunks(ids, _CHANNEL_CHUNK_SIZE):
            payload = self._request(
                "/channels",
                {
                    "part": "snippet,statistics",
                    "id": ",".join(chunk),
                    "maxResults": str(len(chunk)),
                },
            )
            self.last_quota_units += _READ_QUOTA_UNITS
            self.quota_units_used += _READ_QUOTA_UNITS
            for item in payload.get("items") or []:
                channel = self._channel_from_item(item)
                if channel is not None:
                    found[channel.channel_id] = channel
        return found

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _chunks(ids: list[str], size: int) -> list[list[str]]:
        cleaned = [identifier.strip() for identifier in ids if identifier and identifier.strip()]
        return [cleaned[index : index + size] for index in range(0, len(cleaned), size)]

    def _request(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        query = dict(params)
        query["key"] = self._api_key.get_secret_value()
        proxy = self._proxy_url if self._proxy_url else None
        client = self._client or httpx.Client(
            timeout=httpx.Timeout(self.timeout_seconds),
            trust_env=False,
            proxy=proxy,
            verify=False,
        )
        try:
            response = client.get(f"{self.base_url}{path}", params=query)
        except httpx.TimeoutException:
            raise ProviderError(
                "YouTube API request timed out",
                code="youtube_unavailable",
                details={"provider": "youtube", "reason": "timeout"},
            ) from None
        except httpx.HTTPError as exc:
            reason = "proxy_error" if isinstance(exc, httpx.ProxyError) else "transport_error"
            logger.warning(
                "youtube_request_failed",
                extra={"extra_fields": {"error": type(exc).__name__, "reason": reason, "proxy": bool(proxy)}},
            )
            raise ProviderError(
                "YouTube API is unavailable",
                code="youtube_unavailable",
                details={
                    "provider": "youtube",
                    "reason": reason,
                    "proxy_configured": bool(proxy),
                    "hint": (
                        "Set YOUTUBE_PROXY_URL if this network cannot reach YouTube directly"
                        if not proxy
                        else "Check that the configured YOUTUBE_PROXY_URL is reachable"
                    ),
                },
            ) from None
        finally:
            if self._client is None:
                client.close()

        if response.status_code >= 400:
            self._raise_for_response(response)
        try:
            payload = response.json()
        except ValueError:
            raise ProviderError(
                "YouTube API returned an invalid response",
                code="youtube_unavailable",
                details={"provider": "youtube"},
            ) from None
        if not isinstance(payload, dict):
            return {}
        return payload

    @staticmethod
    def _raise_for_response(response: httpx.Response) -> None:
        status = response.status_code
        reason: str | None = None
        message = "YouTube API request failed"
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if isinstance(payload, dict):
            error = payload.get("error") or {}
            errors = error.get("errors") or []
            if isinstance(errors, list) and errors:
                reason = str(errors[0].get("reason") or "") or None
            message = str(error.get("message") or message)

        details = {"provider": "youtube", "status": status, "reason": reason}
        if status == 403 and reason == "quotaExceeded":
            raise ProviderError(message, code="youtube_quota_exceeded", details=details)
        if status in {400, 401, 403} and reason in {"keyInvalid", "authError", "ipRefererBlocked"}:
            raise ProviderError("YouTube API authentication failed", code="youtube_auth_failed", details=details)
        if status == 401:
            raise ProviderError("YouTube API authentication failed", code="youtube_auth_failed", details=details)
        if status == 403:
            raise ProviderError("YouTube API access is forbidden", code="youtube_auth_failed", details=details)
        if status in {400, 404}:
            raise ProviderError("YouTube API rejected the request", code="youtube_invalid_request", details=details)
        raise ProviderError("YouTube API is unavailable", code="youtube_unavailable", details=details)

    @staticmethod
    def _video_from_item(item: dict[str, Any]) -> YouTubeVideo | None:
        video_id = item.get("id")
        if not video_id:
            return None
        snippet = item.get("snippet") or {}
        content_details = item.get("contentDetails") or {}
        statistics = item.get("statistics") or {}
        duration_iso = content_details.get("duration")
        return YouTubeVideo(
            video_id=str(video_id),
            title=snippet.get("title"),
            description=snippet.get("description"),
            channel_id=snippet.get("channelId"),
            channel_title=snippet.get("channelTitle"),
            channel_url=f"https://www.youtube.com/channel/{snippet['channelId']}" if snippet.get("channelId") else None,
            published_at=_parse_datetime(snippet.get("publishedAt")),
            duration_iso=duration_iso,
            duration_seconds=_iso_duration_to_seconds(duration_iso),
            thumbnail_url=_thumbnail(snippet),
            default_language=snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage"),
            statistics={
                "view_count": _int_or_none(statistics.get("viewCount")),
                "like_count": _int_or_none(statistics.get("likeCount")),
                "comment_count": _int_or_none(statistics.get("commentCount")),
                "favorite_count": _int_or_none(statistics.get("favoriteCount")),
            },
            raw=item,
        )

    @staticmethod
    def _channel_from_item(item: dict[str, Any]) -> YouTubeChannel | None:
        channel_id = item.get("id")
        if not channel_id:
            return None
        snippet = item.get("snippet") or {}
        statistics = item.get("statistics") or {}
        return YouTubeChannel(
            channel_id=str(channel_id),
            title=snippet.get("title"),
            custom_url=snippet.get("customUrl"),
            subscriber_count=_int_or_none(statistics.get("subscriberCount")),
            thumbnail_url=_thumbnail(snippet),
            raw=item,
        )


__all__ = ["YouTubeDataApiProvider", "_iso_duration_to_seconds"]
