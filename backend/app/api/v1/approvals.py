"""Topic approval endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.approvals import (
    ApprovalStatusRead,
    ApprovalSubmitRequest,
    ApprovalValidationRead,
)
from app.services.approvals import ApprovalService

router = APIRouter(tags=["approvals"])


def _service(db: Annotated[Session, Depends(get_db)]) -> ApprovalService:
    return ApprovalService(db)


ServiceDep = Annotated[ApprovalService, Depends(_service)]


@router.get("/cycles/{cycle_id}/approvals", response_model=ApprovalStatusRead)
def get_approval_status(cycle_id: uuid.UUID, service: ServiceDep) -> ApprovalStatusRead:
    return service.status(cycle_id)


@router.post("/cycles/{cycle_id}/approvals/validate", response_model=ApprovalValidationRead)
def validate_approvals(
    cycle_id: uuid.UUID, payload: ApprovalSubmitRequest, service: ServiceDep
) -> ApprovalValidationRead:
    return service.validate(cycle_id, payload).as_read()


@router.post("/cycles/{cycle_id}/approvals", response_model=ApprovalStatusRead)
def submit_approvals(cycle_id: uuid.UUID, payload: ApprovalSubmitRequest, service: ServiceDep) -> ApprovalStatusRead:
    return service.submit(cycle_id, payload)
