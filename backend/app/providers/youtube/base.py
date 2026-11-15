"""Normalized YouTube contracts and provider protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass
class YouTubeVideo:
    """Normalized video metadata, independent of the upstream payload shape."""

    video_id: str
    title: str | None = None
    description: str | None = None
    channel_id: str | None = None
    channel_title: str | None = None
    channel_url: str | None = None
    published_at: datetime | None = None
    duration_iso: str | None = None
    duration_seconds: int | None = None
    thumbnail_url: str | None = None
    default_language: str | None = None
    statistics: dict[str, int | None] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class YouTubeChannel:
    """Normalized channel metadata."""

    channel_id: str
    title: str | None = None
    custom_url: str | None = None
    subscriber_count: int | None = None
    thumbnail_url: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class YouTubeProvider(Protocol):
    """Metadata provider used by manual input and automated discovery."""

    def search_video_ids(
        self,
        query: str,
        *,
        order: str,
        max_results: int,
        published_after: datetime | None = None,
        relevance_language: str | None = None,
    ) -> list[str]:
        """Return video ids for a search query, preserving result order.

        ``order`` is ``"date"`` for the Latest source and ``"viewCount"`` for
        the Popular source.
        """
        ...

    def get_videos(self, ids: list[str]) -> dict[str, YouTubeVideo]:
        """Return found videos keyed by video id. Missing ids are simply absent."""
        ...

    def get_channels(self, ids: list[str]) -> dict[str, YouTubeChannel]:
        """Return found channels keyed by channel id."""
        ...


__all__ = ["YouTubeChannel", "YouTubeProvider", "YouTubeVideo"]
