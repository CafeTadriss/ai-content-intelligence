"""Persistence for the shared extraction cache.

One row per canonical URL. Research looks up a valid row before fetching and
writes one after a successful extraction, so the same page is downloaded once
per TTL window instead of once per topic.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.sources import SourceCacheEntry


class SourceCacheRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def find(self, canonical_url: str) -> SourceCacheEntry | None:
        if not canonical_url:
            return None
        return self.db.scalar(select(SourceCacheEntry).where(SourceCacheEntry.canonical_url == canonical_url))

    def find_valid(self, canonical_url: str, *, now: datetime | None = None) -> SourceCacheEntry | None:
        """Return the row only when it is unexpired and carries usable text."""
        entry = self.find(canonical_url)
        if entry is None:
            return None
        if (now or datetime.now(UTC)) >= entry.expires_at:
            return None
        if not (entry.extracted_text or "").strip():
            return None
        return entry

    def upsert(
        self,
        *,
        canonical_url: str,
        content_hash: str,
        title: str | None,
        extracted_text: str | None,
        http_status: int | None,
        provider: str,
        extraction_method: str | None,
        fetched_at: datetime,
        expires_at: datetime,
        raw_metadata: dict[str, Any] | None = None,
    ) -> SourceCacheEntry:
        entry = self.find(canonical_url)
        if entry is None:
            entry = SourceCacheEntry(canonical_url=canonical_url)
            self.db.add(entry)
        entry.content_hash = content_hash
        entry.title = title
        entry.extracted_text = extracted_text
        entry.http_status = http_status
        entry.provider = provider
        entry.extraction_method = extraction_method
        entry.fetched_at = fetched_at
        entry.expires_at = expires_at
        entry.raw_metadata = dict(raw_metadata or {})
        self.db.flush()
        return entry

    def purge_expired(self, *, now: datetime | None = None) -> int:
        """Delete expired rows; returns the number removed (housekeeping hook)."""
        result = self.db.execute(
            delete(SourceCacheEntry).where(SourceCacheEntry.expires_at < (now or datetime.now(UTC)))
        )
        return int(result.rowcount or 0)


__all__ = ["SourceCacheRepository"]
