"""Reels and shared Long-form selection endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, assert_topic_ids_allowed, get_category_scope, get_db
from app.models.enums import SelectionType
from app.schemas.selections import (
    SelectionRead,
    SelectionSubmitRequest,
    SelectionUpdateRequest,
    SelectionValidationRead,
)
from app.services.selections import SelectionService

router = APIRouter(tags=["selections"])


def _service(db: Annotated[Session, Depends(get_db)]) -> SelectionService:
    return SelectionService(db)


ServiceDep = Annotated[SelectionService, Depends(_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


@router.get("/cycles/{cycle_id}/selections/{selection_type}", response_model=SelectionRead)
def get_selection(
    cycle_id: uuid.UUID,
    selection_type: SelectionType,
    service: ServiceDep,
    scope: ScopeDep,
) -> SelectionRead:
    return service.get(cycle_id, selection_type.value, category_ids=scope.allowed_ids if scope.is_scoped else None)


@router.put("/cycles/{cycle_id}/selections/{selection_type}", response_model=SelectionRead)
def save_selection_draft(
    cycle_id: uuid.UUID,
    selection_type: SelectionType,
    payload: SelectionUpdateRequest,
    service: ServiceDep,
    scope: ScopeDep,
) -> SelectionRead:
    assert_topic_ids_allowed(scope, service.db, payload.topic_ids)
    return service.save_draft(cycle_id, selection_type.value, payload.topic_ids)


@router.post(
    "/cycles/{cycle_id}/selections/{selection_type}/validate",
    response_model=SelectionValidationRead,
)
def validate_selection(
    cycle_id: uuid.UUID,
    selection_type: SelectionType,
    payload: SelectionUpdateRequest,
    service: ServiceDep,
    scope: ScopeDep,
) -> SelectionValidationRead:
    assert_topic_ids_allowed(scope, service.db, payload.topic_ids)
    validation = service.validate(cycle_id, selection_type.value, payload.topic_ids)
    return validation.as_read()


@router.post(
    "/cycles/{cycle_id}/selections/{selection_type}/submit",
    response_model=SelectionRead,
)
def submit_selection(
    cycle_id: uuid.UUID,
    selection_type: SelectionType,
    payload: SelectionSubmitRequest,
    service: ServiceDep,
    scope: ScopeDep,
) -> SelectionRead:
    assert_topic_ids_allowed(scope, service.db, payload.topic_ids)
    return service.submit(cycle_id, selection_type.value, payload.topic_ids)
