"""Category endpoints (creation is admin-only; edits are category-scoped)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db, require_admin
from app.schemas.catalog import CategoryCreate, CategoryRead, CategoryUpdate
from app.services.catalog import CategoryService

router = APIRouter(prefix="/categories", tags=["categories"])


def _service(db: Annotated[Session, Depends(get_db)]) -> CategoryService:
    return CategoryService(db)


ServiceDep = Annotated[CategoryService, Depends(_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


@router.get("", response_model=list[CategoryRead])
def list_categories(
    service: ServiceDep,
    scope: ScopeDep,
    active_only: bool = Query(default=False),
) -> list:
    # Scoped callers only see the categories they manage.
    if scope.is_scoped:
        return service.repo.list(active_only=active_only, category_ids=scope.allowed_ids or [])
    return service.list(active_only=active_only)


@router.post("", response_model=CategoryRead, status_code=201)
def create_category(
    payload: CategoryCreate,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_admin)] = None,
) -> object:
    return service.create(payload)


@router.get("/{category_id}", response_model=CategoryRead)
def get_category(category_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> object:
    scope.assert_allowed(category_id)
    return service.get(category_id)


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    service: ServiceDep,
    scope: ScopeDep,
) -> object:
    scope.assert_allowed(category_id)
    return service.update(category_id, payload)
