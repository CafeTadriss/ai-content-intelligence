"""Multi-source manual input submissions.

A submission is an additive grouping over ordinary ``input_sources`` rows. It
never changes how a source is processed, deduplicated or retried: each item
keeps its own status and error payload, so a partial failure never destroys the
items that succeeded. The service only owns grouping, aggregate counts and the
batch-level audit trail.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import BusinessRuleError, NotFoundError
from app.models.catalog import Category
from app.models.enums import SourceProcessingStatus, SourceType
from app.models.sources import InputSource, InputSubmission, InputSubmissionItem
from app.schemas.sources import (
    InputSubmissionCounts,
    InputSubmissionCreate,
    InputSubmissionRead,
    InputSubmissionSummary,
)

logger = logging.getLogger(__name__)

_SUCCEEDED = {
    SourceProcessingStatus.SUCCESS.value,
    SourceProcessingStatus.PARTIAL_SUCCESS.value,
    SourceProcessingStatus.DUPLICATE.value,
}
_FAILED = {
    SourceProcessingStatus.FAILED.value,
    SourceProcessingStatus.UNAVAILABLE.value,
    SourceProcessingStatus.NO_EXTRACTABLE_TEXT.value,
}
_PENDING = {SourceProcessingStatus.PENDING.value, SourceProcessingStatus.PROCESSING.value}
_RETRYABLE_TYPES = {SourceType.WEB.value, SourceType.YOUTUBE.value}


def _counts(sources: list[InputSource]) -> InputSubmissionCounts:
    counts = InputSubmissionCounts(total=len(sources))
    for source in sources:
        if source.processing_status in _SUCCEEDED:
            counts.succeeded += 1
        elif source.processing_status in _FAILED:
            counts.failed += 1
        elif source.processing_status in _PENDING:
            counts.pending += 1
        else:  # unknown status is surfaced, never silently treated as success
            counts.failed += 1
    return counts


def _status(counts: InputSubmissionCounts) -> str:
    if counts.total == 0:
        return "empty"
    if counts.pending:
        return "processing"
    if counts.failed and counts.succeeded:
        return "partial"
    if counts.failed:
        return "failed"
    return "completed"


class InputSubmissionService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # -- persistence -------------------------------------------------------

    def create(self, category: Category, payload: InputSubmissionCreate) -> InputSubmission:
        submission = InputSubmission(
            category_id=category.id,
            cycle_id=payload.cycle_id,
            label=(payload.label or "").strip() or None,
            note=(payload.note or "").strip() or None,
            created_by=(payload.actor or "").strip() or None,
        )
        self.db.add(submission)
        self.db.commit()
        self.db.refresh(submission)
        return submission

    def get(self, submission_id: uuid.UUID) -> InputSubmission:
        submission = self.db.get(InputSubmission, submission_id)
        if submission is None:
            raise NotFoundError("Input submission not found")
        return submission

    def list(
        self,
        *,
        category_id: uuid.UUID | None = None,
        category_ids: list[uuid.UUID] | None = None,
        cycle_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[InputSubmission], int]:
        filters = []
        if category_id is not None:
            filters.append(InputSubmission.category_id == category_id)
        if category_ids is not None:
            filters.append(InputSubmission.category_id.in_(category_ids))
        if cycle_id is not None:
            filters.append(InputSubmission.cycle_id == cycle_id)
        total = self.db.scalar(select(func.count()).select_from(InputSubmission).where(*filters)) or 0
        rows = list(
            self.db.scalars(
                select(InputSubmission)
                .where(*filters)
                .order_by(InputSubmission.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def add_source(
        self,
        submission_id: uuid.UUID,
        source: InputSource,
        *,
        position: int | None = None,
    ) -> None:
        """Attach a source to a submission (idempotent)."""
        existing = self.db.scalar(
            select(InputSubmissionItem).where(
                InputSubmissionItem.submission_id == submission_id,
                InputSubmissionItem.source_id == source.id,
            )
        )
        if existing is not None:
            return
        if position is None:
            position = (
                self.db.scalar(
                    select(func.coalesce(func.max(InputSubmissionItem.position), -1)).where(
                        InputSubmissionItem.submission_id == submission_id
                    )
                )
                or 0
            ) + 1
        self.db.add(
            InputSubmissionItem(
                submission_id=submission_id,
                source_id=source.id,
                position=position,
            )
        )
        # ``updated_at`` should reflect progress, not only metadata edits.
        submission = self.get(submission_id)
        submission.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(submission)

    def items(self, submission_id: uuid.UUID) -> list[InputSource]:
        rows = self.db.scalars(
            select(InputSource)
            .join(InputSubmissionItem, InputSubmissionItem.source_id == InputSource.id)
            .where(InputSubmissionItem.submission_id == submission_id)
            .options(selectinload(InputSource.category))
            .order_by(InputSubmissionItem.position, InputSubmissionItem.created_at)
        )
        return list(rows)

    # -- read models -------------------------------------------------------

    def summary(self, submission: InputSubmission) -> InputSubmissionSummary:
        sources = self.items(submission.id)
        counts = _counts(sources)
        return InputSubmissionSummary(
            id=submission.id,
            category_id=submission.category_id,
            cycle_id=submission.cycle_id,
            category_slug=submission.category.slug if submission.category else "",
            category_name=submission.category.name if submission.category else "",
            label=submission.label,
            note=submission.note,
            created_by=submission.created_by,
            status=_status(counts),
            counts=counts,
            created_at=submission.created_at,
            updated_at=submission.updated_at,
        )

    def read(self, submission: InputSubmission, *, contract_builder: Any) -> InputSubmissionRead:
        sources = self.items(submission.id)
        counts = _counts(sources)
        summary = InputSubmissionSummary(
            id=submission.id,
            category_id=submission.category_id,
            cycle_id=submission.cycle_id,
            category_slug=submission.category.slug if submission.category else "",
            category_name=submission.category.name if submission.category else "",
            label=submission.label,
            note=submission.note,
            created_by=submission.created_by,
            status=_status(counts),
            counts=counts,
            created_at=submission.created_at,
            updated_at=submission.updated_at,
        )
        return InputSubmissionRead(
            **summary.model_dump(),
            items=[contract_builder(source) for source in sources],
        )

    # -- partial failure ---------------------------------------------------

    def retry_failed(self, submission: InputSubmission, manual_service: Any) -> InputSubmissionRead:
        """Retry every retryable failed item; keep successes untouched.

        One item failing must not prevent the next item from being retried, so
        errors are captured per item and never abort the batch.
        """
        for source in self.items(submission.id):
            if source.processing_status not in _FAILED:
                continue
            if source.source_type not in _RETRYABLE_TYPES:
                continue
            try:
                manual_service.retry(source.id)
            except Exception as exc:
                logger.warning(
                    "submission_retry_item_failed",
                    extra={
                        "extra_fields": {
                            "submission_id": str(submission.id),
                            "source_id": str(source.id),
                            "error": type(exc).__name__,
                        }
                    },
                )
                self.db.rollback()
        self.db.expire_all()
        return self.read(self.get(submission.id), contract_builder=manual_service.build_contract)

    def ensure_category_matches(self, submission: InputSubmission, category_id: uuid.UUID) -> None:
        if submission.category_id != category_id:
            raise BusinessRuleError(
                "Submission belongs to a different category",
                details={"submission_category_id": str(submission.category_id)},
            )


__all__ = ["InputSubmissionService"]
