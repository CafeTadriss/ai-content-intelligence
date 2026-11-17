"""Workflow inspection and cooperative cancellation endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.discovery import DiscoveryCycle
from app.models.enums import DiscoveryCycleStatus, WorkflowType
from app.models.workflow import WorkflowRun
from app.schemas.workflows import WorkflowRead
from app.services.cancellation import cancel_workflow
from app.services.workflows import WorkflowService

router = APIRouter(tags=["workflows"])


def _service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


ServiceDep = Annotated[WorkflowService, Depends(_service)]


@router.get("/workflows/{workflow_id}", response_model=WorkflowRead)
def get_workflow(workflow_id: uuid.UUID, service: ServiceDep) -> WorkflowRun:
    return service.get(workflow_id)


@router.post("/workflows/{workflow_id}/cancel", response_model=WorkflowRead)
def cancel_running_workflow(
    workflow_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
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
