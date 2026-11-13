"""Category endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.catalog import CategoryCreate, CategoryRead, CategoryUpdate
from app.services.catalog import CategoryService

router = APIRouter(prefix="/categories", tags=["categories"])


def _service(db: Annotated[Session, Depends(get_db)]) -> CategoryService:
    return CategoryService(db)


ServiceDep = Annotated[CategoryService, Depends(_service)]


@router.get("", response_model=list[CategoryRead])
def list_categories(service: ServiceDep, active_only: bool = Query(default=False)) -> list:
    return service.list(active_only=active_only)


@router.post("", response_model=CategoryRead, status_code=201)
def create_category(payload: CategoryCreate, service: ServiceDep) -> object:
    return service.create(payload)


@router.get("/{category_id}", response_model=CategoryRead)
def get_category(category_id: uuid.UUID, service: ServiceDep) -> object:
    return service.get(category_id)


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(category_id: uuid.UUID, payload: CategoryUpdate, service: ServiceDep) -> object:
    return service.update(category_id, payload)
