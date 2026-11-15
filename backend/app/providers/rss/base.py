"""Normalized RSS/Atom contracts independent of the parser implementation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass
class FeedItem:
    item_id: str | None
    title: str | None = None
    link: str | None = None
    summary: str | None = None
    author: str | None = None
    published_at: datetime | None = None
    thumbnail_url: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class FeedFetch:
    url: str
    status_code: int | None = None
    not_modified: bool = False
    etag: str | None = None
    last_modified: str | None = None
    items: list[FeedItem] = field(default_factory=list)
    error: str | None = None


class FeedReader(Protocol):
    def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        max_items: int = 20,
    ) -> FeedFetch:
        """Return feed items or a structured error; never raise for upstream problems."""
        ...


__all__ = ["FeedFetch", "FeedItem", "FeedReader"]
