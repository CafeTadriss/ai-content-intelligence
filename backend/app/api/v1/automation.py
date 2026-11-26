"""Automation policy endpoints (Phase 6).

Reading requires editor permissions; changing a policy requires admin. The
catalog itself is fixed in code — only the on/off state is persisted — so an
enabled flag can never invent a new automated step, and human gates are not
part of the catalog at all.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin, require_editor
from app.schemas.automation import (
    AutomationPoliciesRead,
    AutomationPoliciesUpdate,
    AutomationPolicyRead,
)
from app.services.automation import HUMAN_GATES_NOTE, AutomationPolicyService

router = APIRouter(prefix="/automation-policies", tags=["automation"])


def _service(db: Annotated[Session, Depends(get_db)]) -> AutomationPolicyService:
    return AutomationPolicyService(db)


ServiceDep = Annotated[AutomationPolicyService, Depends(_service)]


def _read_items(service: AutomationPolicyService) -> list[AutomationPolicyRead]:
    return [AutomationPolicyRead.model_validate(item) for item in service.snapshot()]


@router.get("", response_model=AutomationPoliciesRead)
def list_automation_policies(
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> AutomationPoliciesRead:
    return AutomationPoliciesRead(policies=_read_items(service), human_gates_note=HUMAN_GATES_NOTE)


@router.put("", response_model=AutomationPoliciesRead)
def update_automation_policies(
    payload: AutomationPoliciesUpdate,
    service: ServiceDep,
    principal: Annotated[object, Depends(require_admin)],
) -> AutomationPoliciesRead:
    updated_by = getattr(principal, "username", None) or getattr(principal, "email", None)
    for item in payload.policies:
        service.set_enabled(item.transition, enabled=item.enabled, updated_by=updated_by)
    service.db.commit()
    return AutomationPoliciesRead(policies=_read_items(service), human_gates_note=HUMAN_GATES_NOTE)
