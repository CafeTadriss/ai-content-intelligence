"""Topic approval endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.api.deps import (
    CategoryScope,
    assert_topic_ids_allowed,
    get_category_scope,
    get_db,
    require_reviewer,
)
from app.core.errors import BusinessRuleError, ConflictError
from app.models.enums import WorkflowType
from app.schemas.approvals import (
    ApprovalStatusRead,
    ApprovalSubmitRead,
    ApprovalSubmitRequest,
    ApprovalValidationRead,
)
from app.services.approvals import ApprovalService
from app.services.dispatch import dispatch_workflow
from app.services.workflows import WorkflowService

router = APIRouter(tags=["approvals"])


def _service(db: Annotated[Session, Depends(get_db)]) -> ApprovalService:
    return ApprovalService(db)


ServiceDep = Annotated[ApprovalService, Depends(_service)]

ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _workflow_service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


WorkflowServiceDep = Annotated[WorkflowService, Depends(_workflow_service)]


@router.get("/cycles/{cycle_id}/approvals", response_model=ApprovalStatusRead)
def get_approval_status(cycle_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> ApprovalStatusRead:
    return service.status(cycle_id, category_ids=scope.allowed_ids if scope.is_scoped else None)


@router.post("/cycles/{cycle_id}/approvals/validate", response_model=ApprovalValidationRead)
def validate_approvals(
    cycle_id: uuid.UUID,
    payload: ApprovalSubmitRequest,
    service: ServiceDep,
    scope: Annotated[CategoryScope, Depends(get_category_scope)],
) -> ApprovalValidationRead:
    assert_topic_ids_allowed(scope, service.db, (decision.topic_id for decision in payload.decisions))
    return service.validate(cycle_id, payload).as_read()


@router.post("/cycles/{cycle_id}/approvals", response_model=ApprovalSubmitRead)
def submit_approvals(
    cycle_id: uuid.UUID,
    payload: ApprovalSubmitRequest,
    service: ServiceDep,
    workflows: WorkflowServiceDep,
    background_tasks: BackgroundTasks,
    scope: Annotated[CategoryScope, Depends(get_category_scope)],
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> ApprovalSubmitRead:
    # Managers may only approve topics inside their own categories.
    assert_topic_ids_allowed(scope, service.db, (decision.topic_id for decision in payload.decisions))
    status = service.submit(cycle_id, payload)
    research_workflow_id: uuid.UUID | None = None
    advanced = False
    if status.is_complete:
        # Approval is the only automatic hand-off: once the configured counts
        # are exact, research starts without an extra click. Existing or
        # finished research is not restarted.
        try:
            research = workflows.auto_advance_after_approval(cycle_id)
        except (BusinessRuleError, ConflictError):
            research = None
        if research is not None:
            dispatch_workflow(background_tasks, research.id, WorkflowType.RESEARCH.value)
            research_workflow_id = research.id
            advanced = True
    return ApprovalSubmitRead(
        **status.model_dump(),
        research_workflow_id=research_workflow_id,
        advanced=advanced,
    )
