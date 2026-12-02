"""Attach input tools to a discovery cycle.

The cycle page and the MCP server share these operations:

* a reviewer adds a URL/video/text as a **manual** source (priority 1);
* an agent runs a web/YouTube/RSS tool and its results become **automated**
  sources (priority 2) tied to the same cycle.

Both paths write to ``input_sources`` through the shared input contract, so the
cycle's normal discovery pass picks them up in priority order.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.catalog import Category
from app.models.discovery import DiscoveryCycle
from app.models.enums import SourceProcessingStatus
from app.models.sources import InputSource
from app.schemas.sources import ManualTextInput, ManualWebInput, ManualYouTubeInput
from app.services.input_sources import IngestOutcome, InputSourceService
from app.services.manual_input import ManualInputService
from app.services.source_registry import SourceRegistryService


class CycleSourceService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.manual = ManualInputService(db)
        self.inputs = InputSourceService(db)
        self.registry = SourceRegistryService(db)

    # -- helpers -----------------------------------------------------------

    def _cycle(self, cycle_id: uuid.UUID) -> DiscoveryCycle:
        cycle = self.db.get(DiscoveryCycle, cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        return cycle

    def _category(self, category_id: uuid.UUID) -> Category:
        category = self.db.get(Category, category_id)
        if category is None or not category.is_active:
            raise NotFoundError("Category not found or inactive")
        return category

    def _attach_source(self, source: InputSource, cycle: DiscoveryCycle) -> InputSource:
        source.discovery = {
            **dict(source.discovery or {}),
            "cycle_id": str(cycle.id),
            "attached_at": datetime.now(UTC).isoformat(),
        }
        source.raw_metadata = {**dict(source.raw_metadata or {}), "cycle_id": str(cycle.id)}
        self.db.commit()
        return source

    def _attach(self, outcome: IngestOutcome, cycle: DiscoveryCycle) -> InputSource:
        return self._attach_source(outcome.source, cycle)

    def attach_source(self, source: InputSource, cycle_id: uuid.UUID) -> InputSource:
        """Attach an already-persisted source (for example a batch item)."""
        return self._attach_source(source, self._cycle(cycle_id))

    # -- manual (priority 1) ----------------------------------------------

    def add_manual(
        self,
        *,
        cycle_id: uuid.UUID,
        category_id: uuid.UUID,
        url: str | None = None,
        text: str | None = None,
        title: str | None = None,
        note: str | None = None,
        tags: list[str] | None = None,
    ) -> IngestOutcome:
        cycle = self._cycle(cycle_id)
        category = self._category(category_id)
        cleaned_url = (url or "").strip()

        if text and text.strip():
            outcome = self.manual.ingest_text(
                ManualTextInput(
                    category_id=category.id,
                    text=text,
                    title=title,
                    note=note,
                    tags=tags or [],
                ),
                category,
            )
        elif cleaned_url:
            is_youtube = "youtube.com" in cleaned_url or "youtu.be" in cleaned_url
            payload: ManualYouTubeInput | ManualWebInput
            if is_youtube:
                payload = ManualYouTubeInput(
                    category_id=category.id, url=cleaned_url, title=title, note=note, tags=tags or []
                )
                outcome = self.manual.ingest_youtube(payload, category)
            else:
                payload = ManualWebInput(
                    category_id=category.id, url=cleaned_url, title=title, note=note, tags=tags or []
                )
                outcome = self.manual.ingest_web(payload, category)
        else:
            raise BusinessRuleError("Provide a URL or text for the manual source.")

        self._attach(outcome, cycle)
        return outcome

    # -- automated tools (priority 2) -------------------------------------

    def ingest_tool_results(
        self,
        *,
        cycle_id: uuid.UUID,
        category_id: uuid.UUID,
        results: list[dict[str, Any]],
        provider: str,
        limit: int = 5,
    ) -> int:
        """Persist tool results as automated registry rows attached to the cycle.

        The registry uses the same dedupe keys as manual input, so a URL the
        reviewer already added manually is reused instead of duplicated.
        Results stay ``pending`` so the cycle's discovery pass promotes them
        into topics exactly as before.
        """
        cycle = self._cycle(cycle_id)
        category = self._category(category_id)
        created = 0
        for result in results[: max(1, limit)]:
            url = str(result.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            source, is_new = self.registry.ensure_automated_result(
                category=category,
                url=url,
                title=(result.get("title") or "")[:500] or None,
                snippet=(result.get("snippet") or result.get("summary") or "")[:4000] or None,
                provider=provider,
                cycle_id=cycle.id,
                origin="cycle_tool",
                processing_status=SourceProcessingStatus.PENDING.value,
                tool_origin=True,
            )
            self._attach_source(source, cycle)
            if is_new:
                created += 1
        return created


__all__ = ["CycleSourceService"]
