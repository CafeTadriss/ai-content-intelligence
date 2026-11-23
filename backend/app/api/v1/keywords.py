"""Keyword endpoints (category-scoped)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db
from app.schemas.catalog import KeywordCreate, KeywordRead, KeywordUpdate
from app.schemas.common import Page
from app.services.catalog import KeywordService

router = APIRouter(prefix="/keywords", tags=["keywords"])


def _service(db: Annotated[Session, Depends(get_db)]) -> KeywordService:
    return KeywordService(db)


ServiceDep = Annotated[KeywordService, Depends(_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


@router.get("", response_model=Page[KeywordRead])
def list_keywords(
    service: ServiceDep,
    scope: ScopeDep,
    category_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Page[KeywordRead]:
    # Non-admin callers only ever see keywords of their own categories.
    if scope.is_scoped:
        if category_id is not None:
            scope.assert_allowed(category_id)
        items, total = service.list_scoped(
            scope.allowed_ids or [],
            category_id=category_id,
            is_active=is_active,
            search=search,
            limit=limit,
            offset=offset,
        )
    else:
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
def create_keyword(payload: KeywordCreate, service: ServiceDep, scope: ScopeDep) -> object:
    scope.assert_allowed(payload.category_id)
    return service.create(payload)


@router.get("/{keyword_id}", response_model=KeywordRead)
def get_keyword(keyword_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> object:
    keyword = service.get(keyword_id)
    scope.assert_allowed(keyword.category_id)
    return keyword


@router.patch("/{keyword_id}", response_model=KeywordRead)
def update_keyword(keyword_id: uuid.UUID, payload: KeywordUpdate, service: ServiceDep, scope: ScopeDep) -> object:
    keyword = service.get(keyword_id)
    scope.assert_allowed(keyword.category_id)
    if payload.category_id is not None:
        scope.assert_allowed(payload.category_id)
    return service.update(keyword_id, payload)
