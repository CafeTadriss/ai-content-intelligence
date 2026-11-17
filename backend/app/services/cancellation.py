"""Cooperative cancellation for long-running workflows.

Background workers cannot be killed safely from another request, so they check
a small shared state between iterations. The cancel endpoint marks the
workflow row as ``cancelled``; each loop calls :func:`ensure_not_cancelled`
and raises :class:`WorkflowCancelled` as soon as the flag is visible.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models.enums import WorkflowStatus
from app.models.workflow import WorkflowRun

TERMINAL_STATUSES = {
    WorkflowStatus.COMPLETED.value,
    WorkflowStatus.PARTIAL.value,
    WorkflowStatus.FAILED.value,
    WorkflowStatus.CANCELLED.value,
}

CANCEL_MESSAGE = "اجرای فرایند به درخواست کاربر لغو شد."


class WorkflowCancelled(Exception):
    """Raised inside a stage loop when the user cancels its workflow."""

    def __init__(self, message: str = CANCEL_MESSAGE) -> None:
        super().__init__(message)


def is_cancelled(db: Session, workflow_id: uuid.UUID) -> bool:
    """Read the persisted flag without trusting a possibly stale ORM object."""

    status = db.scalar(select(WorkflowRun.status).where(WorkflowRun.id == workflow_id))
    return status == WorkflowStatus.CANCELLED.value


def ensure_not_cancelled(db: Session, workflow_id: uuid.UUID) -> None:
    if is_cancelled(db, workflow_id):
        raise WorkflowCancelled()


def mark_cancelled(
    db: Session,
    workflow: WorkflowRun,
    *,
    reason: str | None = None,
) -> WorkflowRun:
    """Persist the cancelled state and release the active-workflow slot."""

    if workflow.status in TERMINAL_STATUSES:
        raise ConflictError(
            "این فرایند قبلاً پایان یافته و قابل لغو نیست.",
            details={"status": workflow.status},
        )

    metadata: dict[str, Any] = dict(workflow.extra_metadata or {})
    metadata.update(
        {
            "cancelled_at": datetime.now(UTC).isoformat(),
            "cancel_reason": reason or None,
            "cancelled": True,
        }
    )
    workflow.status = WorkflowStatus.CANCELLED.value
    workflow.completed_at = datetime.now(UTC)
    workflow.extra_metadata = metadata
    workflow.error_message = None
    db.commit()
    db.refresh(workflow)
    return workflow


def cancel_workflow(
    db: Session,
    workflow_id: uuid.UUID,
    *,
    reason: str | None = None,
) -> WorkflowRun:
    workflow = db.get(WorkflowRun, workflow_id)
    if workflow is None:
        raise NotFoundError("Workflow not found")
    return mark_cancelled(db, workflow, reason=reason)


__all__ = [
    "CANCEL_MESSAGE",
    "TERMINAL_STATUSES",
    "WorkflowCancelled",
    "cancel_workflow",
    "ensure_not_cancelled",
    "is_cancelled",
    "mark_cancelled",
]
