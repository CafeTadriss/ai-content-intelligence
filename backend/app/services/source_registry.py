"""Unified source registry operations.

``input_sources`` is the canonical registry: manual submissions, cycle tool
results and keyword-search results all resolve to one row per dedupe key.
Derived rows (``topic_sources``, ``research_sources``) point back at the
registry entry through ``input_source_id`` so provenance is queryable instead
of being buried in JSON metadata.

This service owns the two write paths the cycle needs:

* :meth:`ensure_automated_result` — find-or-create the registry row for one
  provider result, with a stable dedupe key (web URL or YouTube video id).
* :meth:`attach_to_cycle` — record that an existing registry row belongs to a
  cycle, without duplicating it.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.catalog import Category
from app.models.discovery import DiscoveryCycle
from app.models.enums import InputMethod, SourceProcessingStatus, SourceType
from app.models.sources import InputSource
from app.providers.youtube.urls import parse_youtube_video_id, youtube_watch_url
from app.repositories.sources import InputSourceRepository
from app.shared.urls import canonical_dedupe_key, normalize_url, priority_for

logger = logging.getLogger(__name__)


class SourceRegistryService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.sources = InputSourceRepository(db)

    def find_by_url(self, url: str | None) -> InputSource | None:
        return self.sources.find_by_url(url)

    def ensure_automated_result(
        self,
        *,
        category: Category,
        url: str,
        title: str | None,
        snippet: str | None,
        provider: str,
        cycle_id: uuid.UUID | None = None,
        origin: str = "cycle_search",
        processing_status: str = SourceProcessingStatus.SUCCESS.value,
        tool_origin: bool = False,
    ) -> tuple[InputSource, bool]:
        """Return ``(source, created)`` for one provider result.

        ``processing_status`` defaults to ``success``: keyword-search results
        have already been consumed by this cycle, so a later cycle must not
        re-ingest them. Cycle tool results pass ``pending`` to preserve the
        existing "tool results feed the next discovery pass" behaviour.
        """
        video_id = parse_youtube_video_id(url)
        if video_id:
            source_type = SourceType.YOUTUBE.value
            canonical_url = youtube_watch_url(video_id)
            dedupe_key = canonical_dedupe_key(source_type, video_id=video_id)
        else:
            source_type = SourceType.WEB.value
            canonical_url = normalize_url(url) or url
            dedupe_key = canonical_dedupe_key(source_type, url=canonical_url)

        existing = self.sources.find_by_dedupe_key(dedupe_key)
        if existing is None:
            existing = self.sources.find_by_url(canonical_url)
        if existing is not None:
            if tool_origin:
                # The tool found a URL that was already registered (often a
                # manual submission). Keep the manual priority but record that
                # a tool also surfaced it.
                existing.discovery = {
                    **dict(existing.discovery or {}),
                    "tool_origin": True,
                    "last_tool_provider": provider,
                }
                existing.raw_metadata = {
                    **dict(existing.raw_metadata or {}),
                    "tool": provider,
                }
                self.db.commit()
            return existing, False

        discovery: dict[str, Any] = {"provider": provider, "origin": origin}
        if cycle_id is not None:
            # ``cycle_id`` means "explicitly attached to this cycle" and drives
            # the cycle source list/monitoring counters. A keyword-search result
            # is only a by-product, so it records its originating cycle under a
            # separate key and never inflates the attached count.
            if tool_origin:
                discovery["cycle_id"] = str(cycle_id)
            else:
                discovery["origin_cycle_id"] = str(cycle_id)
        if tool_origin:
            discovery["tool_origin"] = True

        raw_metadata: dict[str, Any] = {"provider": provider, "registry_origin": origin}
        if tool_origin:
            raw_metadata["tool"] = provider

        source = InputSource(
            source_type=source_type,
            input_method=InputMethod.AUTOMATED.value,
            priority=priority_for(InputMethod.AUTOMATED),
            category_id=category.id,
            original_url=url[:2048],
            canonical_url=canonical_url[:2048],
            title=(title or "")[:500] or None,
            description=(snippet or "")[:4000] or None,
            publisher=provider[:255] or None,
            raw_metadata=raw_metadata,
            discovery=discovery,
            discovered_at=datetime.now(UTC),
            processing_status=processing_status,
            dedupe_key=dedupe_key,
        )
        try:
            self.sources.add(source)
            self.db.commit()
        except IntegrityError:
            # A concurrent discovery pass created the same dedupe key first.
            self.db.rollback()
            existing = self.sources.find_by_dedupe_key(dedupe_key)
            if existing is None:
                raise
            logger.info(
                "source_registry_dedupe_race_resolved",
                extra={"extra_fields": {"dedupe_key": dedupe_key, "source_id": str(existing.id)}},
            )
            return existing, False
        return source, True

    def attach_to_cycle(self, *, cycle: DiscoveryCycle, source_ids: list[uuid.UUID]) -> list[InputSource]:
        """Attach existing registry rows to a cycle (provenance only)."""
        attached: list[InputSource] = []
        now = datetime.now(UTC).isoformat()
        for source_id in source_ids:
            source = self.sources.get(source_id)
            if source is None:
                raise NotFoundError(f"Source {source_id} not found")
            source.discovery = {
                **dict(source.discovery or {}),
                "cycle_id": str(cycle.id),
                "attached_at": now,
            }
            source.raw_metadata = {**dict(source.raw_metadata or {}), "cycle_id": str(cycle.id)}
            attached.append(source)
        if attached:
            self.db.commit()
        return attached


__all__ = ["SourceRegistryService"]
