"""Recover state left behind when the backend process is interrupted.

A background workflow runs inside the API process. If the container (or the
process) is restarted mid-run, the workflow row, the item being written and any
open research run stay in a non-terminal state forever. Because an active
workflow blocks new runs, that stale state looks like the pipeline is frozen.

Recovery runs once at startup, before the application starts serving traffic.
It is safe for a single-worker deployment; the MVP runs one uvicorn worker.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.content import ContentItem
from app.models.enums import ContentItemStatus, ResearchRunStatus, WorkflowStatus
from app.models.research import ResearchRun
from app.models.workflow import WorkflowRun
from app.services.content import refresh_package_statuses

logger = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "Interrupted before completion (application restart)."
INTERRUPTED_ITEM_MESSAGE = "Generation was interrupted by an application restart."


def recover_interrupted_state(db: Session) -> dict[str, int]:
    """Mark orphaned workflows/items/runs as failed and refresh packages."""

    now = datetime.now(UTC)
    active_statuses = (WorkflowStatus.PENDING.value, WorkflowStatus.RUNNING.value)

    workflows = list(db.scalars(select(WorkflowRun).where(WorkflowRun.status.in_(active_statuses))))
    for workflow in workflows:
        workflow.status = WorkflowStatus.FAILED.value
        workflow.completed_at = now
        workflow.error_message = INTERRUPTED_MESSAGE

    items = list(db.scalars(select(ContentItem).where(ContentItem.status == ContentItemStatus.GENERATING.value)))
    for item in items:
        item.status = ContentItemStatus.FAILED.value
        item.error_message = INTERRUPTED_ITEM_MESSAGE

    research_runs = list(db.scalars(select(ResearchRun).where(ResearchRun.status == ResearchRunStatus.RUNNING.value)))
    for run in research_runs:
        run.status = ResearchRunStatus.FAILED.value
        run.completed_at = now
        run.error_message = INTERRUPTED_MESSAGE

    cycle_ids = {item.discovery_cycle_id for item in items}
    cycle_ids |= {workflow.discovery_cycle_id for workflow in workflows if workflow.discovery_cycle_id}
    for cycle_id in cycle_ids:
        refresh_package_statuses(db, cycle_id)

    db.commit()
    return {
        "workflows": len(workflows),
        "items": len(items),
        "research_runs": len(research_runs),
        "cycles": len(cycle_ids),
    }


__all__ = ["recover_interrupted_state"]
