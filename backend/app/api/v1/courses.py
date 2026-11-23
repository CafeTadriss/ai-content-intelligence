"""Course catalog endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_editor
from app.schemas.catalog import CourseCreate, CourseRead, CourseUpdate
from app.schemas.common import Page
from app.services.catalog import CourseService

router = APIRouter(prefix="/courses", tags=["courses"])


def _service(db: Annotated[Session, Depends(get_db)]) -> CourseService:
    return CourseService(db)


ServiceDep = Annotated[CourseService, Depends(_service)]


@router.get("", response_model=Page[CourseRead])
def list_courses(
    service: ServiceDep,
    department: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Page[CourseRead]:
    items, total = service.list(
        department=department,
        is_active=is_active,
        search=search,
        limit=limit,
        offset=offset,
    )
    return Page[CourseRead](
        items=[CourseRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=CourseRead, status_code=201)
def create_course(
    payload: CourseCreate,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> object:
    return service.create(payload)


@router.get("/{course_id}", response_model=CourseRead)
def get_course(course_id: uuid.UUID, service: ServiceDep) -> object:
    return service.get(course_id)


@router.patch("/{course_id}", response_model=CourseRead)
def update_course(
    course_id: uuid.UUID,
    payload: CourseUpdate,
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> object:
    return service.update(course_id, payload)
