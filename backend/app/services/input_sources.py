"""Shared input-source ingestion: deduplication and manual-priority promotion.

The service receives fully normalized values from manual input services and
automated discovery adapters. It never imports a provider module, so both paths
produce exactly the same persisted contract.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.catalog import Category
from app.models.enums import InputMethod, SourceProcessingStatus
from app.models.sources import InputSource
from app.repositories.sources import InputSourceRepository
from app.schemas.input_contract import InputContract
from app.shared.urls import priority_for

logger = logging.getLogger(__name__)


def _plain(value: str) -> str:
    """Accept both string enums and raw strings."""
    return value.value if isinstance(value, Enum) else str(value)


@dataclass
class IngestOutcome:
    source: InputSource
    deduplicated: bool = False
    upgraded: bool = False


class InputSourceService:
    """Persist an input source exactly once per dedupe key.

    Promotion policy (spec section 5): when a manual submission matches a source
    that was discovered automatically, the row is promoted in place instead of
    duplicated. The previous ``discovery`` payload is appended to
    ``raw_metadata["discovery_history"]`` as an append-only audit trail and the
    live ``discovery`` block is replaced by the manual payload. Extracted fields
    from the discovery run are kept, because the discovered row already carries
    provider metadata; the manual submission contributes identity, user metadata
    and priority. A promoted row returns to ``pending`` with its stale error
    cleared, so the downstream processor re-runs on the manual input.

    Every persisted source is also compared against the vector store. The
    verdict is attached to ``raw_metadata["duplicate_check"]`` so reviewers and
    downstream stages see it without another query. A missing vector table (for
    example during migrations) never blocks ingestion.
    """

    def __init__(self, db: Session, duplicate_checker: Any = None) -> None:
        self.db = db
        self.sources = InputSourceRepository(db)
        self._duplicate_checker = duplicate_checker

    def _check_duplicates(self, source: InputSource, category: Category) -> None:
        try:
            from app.services.duplicate_checker import DuplicateChecker

            checker = self._duplicate_checker or DuplicateChecker(self.db)
            result = checker.check(
                title=source.title or "",
                text=source.description or "",
                angle=source.raw_metadata.get("content_angle", "") if source.raw_metadata else "",
                category_slug=category.slug,
                channel=None,
            )
            raw_metadata = dict(source.raw_metadata or {})
            raw_metadata["duplicate_check"] = result.as_metadata()
            source.raw_metadata = raw_metadata
            self.db.commit()
        except Exception as exc:
            logger.warning(
                "duplicate_check_skipped",
                extra={"extra_fields": {"source_id": str(source.id), "error": type(exc).__name__}},
            )
            self.db.rollback()

    def ingest(
        self,
        *,
        source_type: str,
        input_method: str,
        category: Category,
        dedupe_key: str | None = None,
        original_url: str | None = None,
        canonical_url: str | None = None,
        title: str | None = None,
        description: str | None = None,
        author: str | None = None,
        publisher: str | None = None,
        language: str | None = None,
        thumbnail_url: str | None = None,
        published_at: datetime | None = None,
        content_updated_at: datetime | None = None,
        raw_metadata: dict[str, Any] | None = None,
        raw_content: dict[str, Any] | None = None,
        discovery: dict[str, Any] | None = None,
        user_metadata: dict[str, Any] | None = None,
        processing_status: str = SourceProcessingStatus.PENDING.value,
        error: dict[str, Any] | None = None,
        submitted_at: datetime | None = None,
        discovered_at: datetime | None = None,
    ) -> IngestOutcome:
        method = _plain(input_method)
        priority = priority_for(method)
        now = datetime.now(UTC)

        if dedupe_key:
            existing = self.sources.find_by_dedupe_key(dedupe_key)
            if existing is not None:
                return self._resolve_existing(
                    existing,
                    category=category,
                    input_method=method,
                    discovery=discovery,
                    user_metadata=user_metadata,
                    submitted_at=submitted_at,
                )

        source = InputSource(
            source_type=_plain(source_type),
            input_method=method,
            priority=priority,
            category_id=category.id,
            original_url=original_url,
            canonical_url=canonical_url,
            title=title,
            description=description,
            author=author,
            publisher=publisher,
            language=language,
            thumbnail_url=thumbnail_url,
            published_at=published_at,
            content_updated_at=content_updated_at,
            raw_metadata=dict(raw_metadata or {}),
            raw_content=dict(raw_content or {}),
            discovery=dict(discovery or {}),
            user_metadata=dict(user_metadata or {}),
            # The submission path owns its timestamp; a missing one is filled
            # here so the contract always explains where the source came from.
            submitted_at=submitted_at
            if submitted_at is not None
            else (now if method == InputMethod.MANUAL.value else None),
            discovered_at=(
                discovered_at if discovered_at is not None else (now if method == InputMethod.AUTOMATED.value else None)
            ),
            processing_status=_plain(processing_status),
            dedupe_key=dedupe_key,
            error=error,
        )

        try:
            self.sources.add(source)
        except IntegrityError:
            # A concurrent ingest created the same dedupe key first. Re-read the
            # winner and apply the normal duplicate/promotion policy to it.
            self.db.rollback()
            existing = self.sources.find_by_dedupe_key(dedupe_key)
            if existing is None:
                raise
            logger.info(
                "input_source_dedupe_race_resolved",
                extra={"extra_fields": {"dedupe_key": dedupe_key, "source_id": str(existing.id)}},
            )
            return self._resolve_existing(
                existing,
                category=category,
                input_method=method,
                discovery=discovery,
                user_metadata=user_metadata,
                submitted_at=submitted_at,
            )

        self.db.commit()
        self._check_duplicates(source, category)
        return IngestOutcome(source=source, deduplicated=False, upgraded=False)

    def build_contract(self, source: InputSource) -> InputContract:
        return InputContract.from_model(source)

    def _resolve_existing(
        self,
        source: InputSource,
        *,
        category: Category | None,
        input_method: str,
        discovery: dict[str, Any] | None,
        user_metadata: dict[str, Any] | None,
        submitted_at: datetime | None,
    ) -> IngestOutcome:
        if input_method == InputMethod.MANUAL.value and source.input_method == InputMethod.AUTOMATED.value:
            self._promote(
                source,
                discovery=discovery,
                user_metadata=user_metadata,
                submitted_at=submitted_at,
            )
            self.db.commit()
            logger.info(
                "input_source_promoted_to_manual",
                extra={"extra_fields": {"source_id": str(source.id), "dedupe_key": source.dedupe_key}},
            )
            if category is not None:
                self._check_duplicates(source, category)
            return IngestOutcome(source=source, deduplicated=True, upgraded=True)

        return IngestOutcome(source=source, deduplicated=True, upgraded=False)

    def _promote(
        self,
        source: InputSource,
        *,
        discovery: dict[str, Any] | None,
        user_metadata: dict[str, Any] | None,
        submitted_at: datetime | None,
    ) -> None:
        previous_discovery = dict(source.discovery or {})
        raw_metadata = dict(source.raw_metadata or {})
        if previous_discovery:
            history = list(raw_metadata.get("discovery_history") or [])
            history.append(previous_discovery)
            raw_metadata["discovery_history"] = history

        source.raw_metadata = raw_metadata
        source.discovery = dict(discovery or {})
        source.user_metadata = self._merge_user_metadata(source.user_metadata, user_metadata)
        source.input_method = InputMethod.MANUAL.value
        source.priority = priority_for(InputMethod.MANUAL)
        source.submitted_at = source.submitted_at or submitted_at or datetime.now(UTC)
        source.processing_status = SourceProcessingStatus.PENDING.value
        source.error = None

    @staticmethod
    def _merge_user_metadata(
        existing: dict[str, Any] | None,
        incoming: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Merge notes and tags without discarding the reviewer's earlier work."""
        current = dict(existing or {})
        new = dict(incoming or {})

        note = new.get("note") or current.get("note")
        tags: list[str] = []
        for tag in [*(current.get("tags") or []), *(new.get("tags") or [])]:
            if tag not in tags:
                tags.append(tag)

        merged = {**current, **new}
        merged["note"] = note
        merged["tags"] = tags
        return merged


__all__ = ["IngestOutcome", "InputSourceService"]
