"""Workflow inspection and cooperative cancellation endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_editor
from app.core.config import get_settings
from app.models.discovery import DiscoveryCycle
from app.models.enums import DiscoveryCycleStatus, WorkflowType
from app.models.workflow import WorkflowRun
from app.repositories.discovery import WorkflowRunRepository
from app.schemas.workflows import WorkflowQueueRead, WorkflowRead
from app.services.cancellation import cancel_workflow
from app.services.workflows import WorkflowService

router = APIRouter(tags=["workflows"])


def _service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


ServiceDep = Annotated[WorkflowService, Depends(_service)]


@router.get("/workflows/queue", response_model=WorkflowQueueRead)
def get_workflow_queue(db: Annotated[Session, Depends(get_db)]) -> WorkflowQueueRead:
    """Operational snapshot of the durable queue.

    Declared before ``/workflows/{workflow_id}`` so "queue" is not parsed as a
    UUID path parameter.
    """

    settings = get_settings()
    stats = WorkflowRunRepository(db).queue_stats()
    return WorkflowQueueRead(
        execution_mode=settings.workflow_execution_mode,
        embedded_worker=settings.workflow_worker_embedded,
        stale_after_seconds=settings.workflow_worker_lease_seconds,
        **stats,
    )


@router.get("/workflows/{workflow_id}", response_model=WorkflowRead)
def get_workflow(workflow_id: uuid.UUID, service: ServiceDep) -> WorkflowRun:
    return service.get(workflow_id)


@router.post("/workflows/{workflow_id}/cancel", response_model=WorkflowRead)
def cancel_running_workflow(
    workflow_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> WorkflowRun:
    """Request cancellation.

    The worker notices the flag at the next iteration boundary. Partial results
    already committed stay in place, so a cancelled stage can be resumed.
    """

    workflow = cancel_workflow(db, workflow_id)
    if workflow.discovery_cycle_id and workflow.workflow_type == WorkflowType.DISCOVERY.value:
        cycle = db.get(DiscoveryCycle, workflow.discovery_cycle_id)
        if cycle is not None:
            cycle.status = DiscoveryCycleStatus.CANCELLED.value
            cycle.completed_at = workflow.completed_at
            cycle.error_message = None
            db.commit()
    return workflow


__all__ = ["router"]
