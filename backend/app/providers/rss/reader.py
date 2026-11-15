"""Safe RSS/Atom reader built on the shared SSRF-protected fetcher.

The parser receives already-fetched text and never a URL, so ``feedparser``
cannot make its own network requests. Upstream and parse problems are reported
as data in :class:`FeedFetch`; callers decide how to isolate them.
"""

from __future__ import annotations

import calendar
import json
import logging
from datetime import UTC, datetime
from typing import Any

import feedparser

from app.core.config import Settings, get_settings
from app.providers.fetch.safe_http import FetchError, SafeWebFetcher
from app.providers.rss.base import FeedFetch, FeedItem

logger = logging.getLogger(__name__)

FEED_CONTENT_TYPES = {
    "application/rss+xml",
    "application/atom+xml",
    "application/xml",
    "text/xml",
    "text/html",
    "text/plain",
}

_TITLE_LIMIT = 500
_SUMMARY_LIMIT = 5000
_ERROR_LIMIT = 500
_URL_LIMIT = 2048
_RAW_LIMIT = 20_000


def _clean(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] if text else None


def _safe_raw(value: Any, *, depth: int = 0) -> Any:
    """Convert parser objects into plain JSON-serializable data."""
    if depth > 6:
        return str(value)[:1000]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _safe_raw(item, depth=depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_raw(item, depth=depth + 1) for item in value]
    return str(value)[:1000]


def _parsed_datetime(entry: Any) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)
            except (TypeError, ValueError, OverflowError):
                continue
    return None


def _thumbnail(entry: Any) -> str | None:
    for thumbnail in entry.get("media_thumbnail") or []:
        if isinstance(thumbnail, dict) and thumbnail.get("url"):
            return _clean(thumbnail["url"], _URL_LIMIT)

    for media in entry.get("media_content") or []:
        if not isinstance(media, dict):
            continue
        medium = str(media.get("medium") or "").lower()
        content_type = str(media.get("type") or "").lower()
        if (medium == "image" or content_type.startswith("image/")) and media.get("url"):
            return _clean(media["url"], _URL_LIMIT)

    for link in entry.get("links") or []:
        if not isinstance(link, dict):
            continue
        if str(link.get("rel") or "").lower() != "enclosure":
            continue
        if str(link.get("type") or "").lower().startswith("image/") and link.get("href"):
            return _clean(link["href"], _URL_LIMIT)
    return None


def _feed_item(entry: Any) -> FeedItem:
    # A link is not an identity: guid-less items are deduped by their URL at the
    # discovery layer, which keeps RSS and web sources on one shared key space.
    item_id = _clean(entry.get("id") or entry.get("guid"), _URL_LIMIT)
    link = _clean(entry.get("link"), _URL_LIMIT)
    raw_payload = _safe_raw(dict(entry))
    raw_json = json.dumps(raw_payload, ensure_ascii=False, default=str)
    return FeedItem(
        item_id=item_id,
        title=_clean(entry.get("title"), _TITLE_LIMIT),
        link=link,
        summary=_clean(entry.get("summary") or entry.get("description"), _SUMMARY_LIMIT),
        author=_clean(entry.get("author"), 255),
        published_at=_parsed_datetime(entry),
        thumbnail_url=_thumbnail(entry),
        raw=raw_payload if len(raw_json) <= _RAW_LIMIT else {"truncated": raw_json[:2000]},
    )


def _newest_first(items: list[FeedItem]) -> list[FeedItem]:
    """Sort dated items newest first while keeping undated items in feed order."""
    indexed = list(enumerate(items))
    indexed.sort(
        key=lambda pair: (
            1 if pair[1].published_at is not None else 0,
            pair[1].published_at.timestamp() if pair[1].published_at is not None else 0.0,
            -pair[0],
        ),
        reverse=True,
    )
    return [item for _, item in indexed]


class HttpFeedReader:
    """Fetch and parse feeds; all failures become ``FeedFetch.error`` values."""

    def __init__(self, fetcher: Any = None, *, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.allowed_content_types = set(FEED_CONTENT_TYPES)
        self._fetcher = fetcher or SafeWebFetcher(
            settings=self.settings,
            user_agent=self.settings.rss_user_agent,
            allowed_content_types=self.allowed_content_types,
        )

    def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        max_items: int = 20,
    ) -> FeedFetch:
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        try:
            result = self._fetcher.fetch(
                url,
                extra_headers=headers or None,
                allowed_content_types=self.allowed_content_types,
            )
        except FetchError as exc:
            return FeedFetch(url=url, error=f"fetch_failed: {str(exc)[:_ERROR_LIMIT]}")

        metadata = result.metadata or {}
        response_etag = _clean(metadata.get("etag"), 512)
        response_last_modified = _clean(metadata.get("last_modified"), 128)

        if result.status_code == 304:
            return FeedFetch(
                url=url,
                status_code=304,
                not_modified=True,
                etag=etag or response_etag,
                last_modified=last_modified or response_last_modified,
            )

        try:
            parsed = feedparser.parse(result.text or "")
        except Exception as exc:  # pragma: no cover - parser safety net
            logger.warning(
                "rss_parse_exception",
                extra={"extra_fields": {"url": url, "error": type(exc).__name__}},
            )
            return FeedFetch(
                url=url,
                status_code=result.status_code,
                error=f"feed_parse_error: {str(exc)[:_ERROR_LIMIT]}",
            )

        entries = list(parsed.get("entries") or [])
        if not entries and parsed.get("bozo"):
            message = str(parsed.get("bozo_exception") or "unparseable feed")
            return FeedFetch(
                url=url,
                status_code=result.status_code,
                error=f"feed_parse_error: {message[:_ERROR_LIMIT]}",
            )

        items = [_feed_item(entry) for entry in entries]
        limited = _newest_first(items)[: max(max_items, 0)]
        return FeedFetch(
            url=url,
            status_code=result.status_code,
            etag=response_etag,
            last_modified=response_last_modified,
            items=limited,
        )


__all__ = ["FEED_CONTENT_TYPES", "HttpFeedReader"]
