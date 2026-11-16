"""Input tools shared by the MCP server and the content cycle.

Each function is a thin, typed adapter over an existing provider. Keeping the
logic here (instead of inside the MCP decorators) lets the cycle call exactly
the same code path that an external MCP client sees, so a tool that works in
the UI also works from an agent.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.catalog import Category
from app.providers.rss.reader import HttpFeedReader
from app.providers.search import build_search_provider
from app.providers.youtube.data_api import YouTubeDataApiProvider
from app.providers.youtube.oembed import YouTubeOEmbedProvider
from app.providers.youtube.urls import parse_youtube_video_id


def _youtube(settings: Settings) -> YouTubeDataApiProvider:
    key = settings.youtube_api_key
    if key is None or not key.get_secret_value().strip():
        raise BusinessRuleError(
            "YOUTUBE_API_KEY is not configured; only keyless lookups are available.",
            details={"tool": "youtube"},
        )
    return YouTubeDataApiProvider(
        key,
        settings.youtube_api_base_url,
        settings.youtube_timeout_seconds,
        proxy_url=settings.youtube_proxy_url or None,
    )


def web_search(
    query: str,
    *,
    max_results: int = 5,
    language: str | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Search the web with DuckDuckGo and return normalized results."""
    settings = settings or get_settings()
    provider = build_search_provider(settings)
    results = provider.search(query, max_results=max(1, min(max_results, 20)), language=language)
    return [
        {"title": item.title, "url": item.url, "snippet": item.snippet, "provider": item.provider}
        for item in results
    ]


def youtube_search(
    query: str,
    *,
    max_results: int = 5,
    language: str | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Search YouTube for videos."""
    settings = settings or get_settings()
    provider = _youtube(settings)
    ids = provider.search_video_ids(
        query,
        order="relevance",
        max_results=max(1, min(max_results, 10)),
        relevance_language=language,
    )
    videos = provider.get_videos(ids)
    return [
        {
            "video_id": video.video_id,
            "title": video.title,
            "url": f"https://www.youtube.com/watch?v={video.video_id}",
            "channel": video.channel_title,
            "published_at": video.published_at.isoformat() if video.published_at else None,
        }
        for video in videos.values()
    ]


def youtube_lookup(url: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Return metadata for one YouTube video, with or without an API key."""
    settings = settings or get_settings()
    video_id = parse_youtube_video_id(url)
    if video_id is None:
        raise BusinessRuleError("A valid YouTube URL or video id is required.")
    canonical = f"https://www.youtube.com/watch?v={video_id}"

    key = settings.youtube_api_key
    if key is not None and key.get_secret_value().strip():
        video = _youtube(settings).get_videos([video_id]).get(video_id)
        if video is not None:
            return {
                "video_id": video_id,
                "title": video.title,
                "channel": video.channel_title,
                "channel_id": video.channel_id,
                "url": canonical,
                "description": video.description,
                "published_at": video.published_at.isoformat() if video.published_at else None,
                "thumbnail_url": video.thumbnail_url,
                "provider": "youtube_data_api",
            }

    oembed = YouTubeOEmbedProvider(
        settings.youtube_oembed_url,
        settings.youtube_timeout_seconds,
        proxy_url=settings.youtube_proxy_url or None,
    ).lookup(canonical)
    return {
        "video_id": video_id,
        "title": oembed.get("title"),
        "channel": oembed.get("author_name"),
        "channel_id": None,
        "url": canonical,
        "description": None,
        "published_at": None,
        "thumbnail_url": oembed.get("thumbnail_url"),
        "provider": "youtube_oembed" if oembed else "unavailable",
    }


def rss_fetch(url: str, *, max_items: int = 10, settings: Settings | None = None) -> dict[str, Any]:
    """Fetch and parse an RSS/Atom feed."""
    settings = settings or get_settings()
    result = HttpFeedReader(settings=settings).fetch(url, max_items=max(1, min(max_items, 50)))
    if result.error:
        raise BusinessRuleError(f"Feed could not be read: {result.error}")
    return {
        "url": result.url,
        "items": [
            {
                "title": item.title,
                "url": item.link,
                "summary": item.summary,
                "published_at": item.published_at.isoformat() if item.published_at else None,
            }
            for item in result.items
        ],
    }


def resolve_category(db: Session, category_slug: str) -> Category:
    category = db.query(Category).filter(Category.slug == category_slug, Category.is_active.is_(True)).first()
    if category is None:
        raise NotFoundError(f"Category '{category_slug}' not found or inactive")
    return category


__all__ = [
    "resolve_category",
    "rss_fetch",
    "web_search",
    "youtube_lookup",
    "youtube_search",
]
