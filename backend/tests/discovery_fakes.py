"""Offline fakes for automated discovery tests.

Kept outside ``conftest.py`` so the existing baseline fixtures stay untouched.
Nothing here performs network I/O.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.providers.fetch.safe_http import FetchResult
from app.providers.rss.base import FeedFetch, FeedItem
from app.providers.search.base import SearchResult
from app.providers.web.metadata import WebMetadata
from app.providers.youtube.base import YouTubeChannel, YouTubeVideo


def make_video(
    video_id: str,
    *,
    title: str | None = None,
    description: str | None = None,
    channel_id: str | None = "channel-1",
    channel_title: str | None = "Test Channel",
    published_at: datetime | None = None,
    default_language: str | None = "en",
) -> YouTubeVideo:
    return YouTubeVideo(
        video_id=video_id,
        title=title or f"Video {video_id}",
        description=description or f"Description for video {video_id} in English.",
        channel_id=channel_id,
        channel_title=channel_title,
        channel_url=f"https://www.youtube.com/channel/{channel_id}" if channel_id else None,
        published_at=published_at or datetime.now(UTC),
        duration_iso="PT10M",
        duration_seconds=600,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hq.jpg",
        default_language=default_language,
        statistics={"view_count": 1000, "like_count": 50, "comment_count": 5, "favorite_count": 0},
    )


class FakeYouTubeDiscoveryProvider:
    name = "youtube_fake"

    def __init__(
        self,
        *,
        searches: dict[Any, list[str]] | None = None,
        videos: dict[str, YouTubeVideo] | None = None,
        channels: dict[str, YouTubeChannel] | None = None,
        search_errors: dict[Any, Exception] | None = None,
        videos_error: Exception | None = None,
        channels_error: Exception | None = None,
    ) -> None:
        self.searches = searches or {}
        self.videos = videos or {}
        self.channels = channels or {}
        self.search_errors = search_errors or {}
        self.videos_error = videos_error
        self.channels_error = channels_error
        self.last_quota_units = 0
        self.quota_units_used = 0
        self.search_calls: list[dict[str, Any]] = []
        self.video_calls: list[list[str]] = []
        self.channel_calls: list[list[str]] = []

    def search_video_ids(
        self,
        query: str,
        *,
        order: str,
        max_results: int,
        published_after: datetime | None = None,
        relevance_language: str | None = None,
    ) -> list[str]:
        self.search_calls.append(
            {
                "query": query,
                "order": order,
                "max_results": max_results,
                "published_after": published_after,
                "relevance_language": relevance_language,
            }
        )
        self.last_quota_units = 100
        self.quota_units_used += 100

        error = self.search_errors.get((query, order)) or self.search_errors.get(query)
        if error is not None:
            raise error

        ids = self.searches.get((query, order))
        if ids is None:
            ids = self.searches.get(query, [])
        deduplicated: list[str] = []
        for video_id in ids:
            if video_id not in deduplicated:
                deduplicated.append(video_id)
        return deduplicated[:max_results]

    def get_videos(self, ids: list[str]) -> dict[str, YouTubeVideo]:
        self.video_calls.append(list(ids))
        self.last_quota_units = 1
        self.quota_units_used += 1
        if self.videos_error is not None:
            raise self.videos_error
        return {video_id: self.videos[video_id] for video_id in ids if video_id in self.videos}

    def get_channels(self, ids: list[str]) -> dict[str, YouTubeChannel]:
        self.channel_calls.append(list(ids))
        self.last_quota_units = 1
        self.quota_units_used += 1
        if self.channels_error is not None:
            raise self.channels_error
        return {channel_id: self.channels[channel_id] for channel_id in ids if channel_id in self.channels}


class FakeDiscoverySearchProvider:
    name = "fake_search"

    def __init__(
        self,
        *,
        results: dict[str, list[SearchResult]] | Any = None,
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.results = results or {}
        self.errors = errors or {}
        self.calls: list[dict[str, Any]] = []

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        language: str | None = None,
    ) -> list[SearchResult]:
        self.calls.append({"query": query, "max_results": max_results, "language": language})
        error = self.errors.get(query)
        if error is not None:
            raise error

        found = self.results(query) if callable(self.results) else self.results.get(query, self.results.get("*", []))
        return list(found)[:max_results]


class FakeFeedReader:
    def __init__(self, responses: dict[str, Any] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[dict[str, Any]] = []

    def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        max_items: int = 20,
    ) -> FeedFetch:
        self.calls.append(
            {
                "url": url,
                "etag": etag,
                "last_modified": last_modified,
                "max_items": max_items,
            }
        )
        response = self.responses.get(url)
        if callable(response):
            response = response(etag=etag, last_modified=last_modified, max_items=max_items)
        if isinstance(response, Exception):
            raise response
        if response is None:
            return FeedFetch(url=url, status_code=200, items=[])
        if isinstance(response, list):
            return FeedFetch(url=url, status_code=200, items=list(response[:max_items]))
        return response


class FakeDiscoveryFetcher:
    """Minimal SSRF-safe fetcher double for web enrichment and feed reads."""

    def __init__(
        self,
        *,
        pages: dict[str, str] | None = None,
        default_html: str = "<html><head><title>Enriched</title></head><body>Body</body></html>",
        error: Exception | None = None,
        status_code: int = 200,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.pages = pages or {}
        self.default_html = default_html
        self.error = error
        self.status_code = status_code
        self.metadata = metadata or {"content_type": "text/html", "etag": None, "last_modified": None}
        self.calls: list[dict[str, Any]] = []

    def fetch(
        self,
        url: str,
        *,
        extra_headers: dict[str, str] | None = None,
        allowed_content_types: set[str] | None = None,
    ) -> FetchResult:
        self.calls.append(
            {
                "url": url,
                "extra_headers": dict(extra_headers or {}),
                "allowed_content_types": set(allowed_content_types) if allowed_content_types else None,
            }
        )
        if self.error is not None:
            raise self.error
        not_modified = self.status_code == 304
        text = "" if not_modified else self.pages.get(url, self.default_html)
        return FetchResult(
            url=url,
            final_url=url,
            status_code=self.status_code,
            content_type=None if not_modified else str(self.metadata.get("content_type") or "text/html"),
            text=text,
            size_bytes=len(text),
            metadata=dict(self.metadata),
        )


class FakeWebMetadataExtractor:
    def __init__(self, metadata: WebMetadata | None = None) -> None:
        self.metadata = metadata or WebMetadata(
            title="Enriched title",
            description="Enriched description in English.",
            author="Enriched Author",
            publisher="Enriched Publisher",
            thumbnail_url="https://cdn.example.com/image.jpg",
        )

    def extract(self, html: str, *, url: str) -> WebMetadata:
        return self.metadata


def make_item(
    item_id: str | None,
    *,
    title: str | None = None,
    link: str | None = None,
    summary: str | None = None,
    author: str | None = None,
    published_at: datetime | None = None,
    thumbnail_url: str | None = None,
) -> FeedItem:
    return FeedItem(
        item_id=item_id,
        title=title or f"Item {item_id}",
        link=link,
        summary=summary or "Item summary in English for discovery tests.",
        author=author,
        published_at=published_at,
        thumbnail_url=thumbnail_url,
    )


__all__ = [
    "FakeDiscoveryFetcher",
    "FakeDiscoverySearchProvider",
    "FakeFeedReader",
    "FakeWebMetadataExtractor",
    "FakeYouTubeDiscoveryProvider",
    "make_item",
    "make_video",
]
