"""Keyword endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.catalog import KeywordCreate, KeywordRead, KeywordUpdate
from app.schemas.common import Page
from app.services.catalog import KeywordService

router = APIRouter(prefix="/keywords", tags=["keywords"])


def _service(db: Annotated[Session, Depends(get_db)]) -> KeywordService:
    return KeywordService(db)


ServiceDep = Annotated[KeywordService, Depends(_service)]


@router.get("", response_model=Page[KeywordRead])
def list_keywords(
    service: ServiceDep,
    category_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Page[KeywordRead]:
    items, total = service.list(
        category_id=category_id,
        is_active=is_active,
        search=search,
        limit=limit,
        offset=offset,
    )
    return Page[KeywordRead](
        items=[KeywordRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=KeywordRead, status_code=201)
def create_keyword(payload: KeywordCreate, service: ServiceDep) -> object:
    return service.create(payload)


@router.get("/{keyword_id}", response_model=KeywordRead)
def get_keyword(keyword_id: uuid.UUID, service: ServiceDep) -> object:
    return service.get(keyword_id)


@router.patch("/{keyword_id}", response_model=KeywordRead)
def update_keyword(keyword_id: uuid.UUID, payload: KeywordUpdate, service: ServiceDep) -> object:
    return service.update(keyword_id, payload)
