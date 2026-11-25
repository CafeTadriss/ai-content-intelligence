"""Unified source registry endpoints.

``GET /sources`` is the registry view over manual and automated sources.
``POST /sources/attach`` links existing registry rows to a cycle without
copying them, so the same URL is never stored twice.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db, require_editor
from app.core.errors import NotFoundError
from app.models.discovery import DiscoveryCycle
from app.repositories.sources import InputSourceRepository
from app.schemas.common import Page
from app.schemas.input_contract import InputContract
from app.services.source_registry import SourceRegistryService

router = APIRouter(tags=["sources"])


def _repo(db: Annotated[Session, Depends(get_db)]) -> InputSourceRepository:
    return InputSourceRepository(db)


def _service(db: Annotated[Session, Depends(get_db)]) -> SourceRegistryService:
    return SourceRegistryService(db)


RepoDep = Annotated[InputSourceRepository, Depends(_repo)]
ServiceDep = Annotated[SourceRegistryService, Depends(_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


class SourceAttachRequest(BaseModel):
    cycle_id: uuid.UUID
    source_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class SourceAttachResponse(BaseModel):
    attached: int
    items: list[InputContract]


@router.get("/sources", response_model=Page[InputContract])
def list_sources(
    repo: RepoDep,
    scope: ScopeDep,
    source_type: str | None = Query(default=None),
    input_method: str | None = Query(default=None),
    processing_status: str | None = Query(default=None),
    provider: str | None = Query(default=None, max_length=64),
    category_id: uuid.UUID | None = Query(default=None),
    cycle_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page[InputContract]:
    if category_id is not None:
        scope.assert_allowed(category_id)
    items, total = repo.list(
        source_type=source_type,
        input_method=input_method,
        processing_status=processing_status,
        provider=provider,
        category_id=category_id,
        category_ids=scope.allowed_ids if scope.is_scoped else None,
        cycle_id=cycle_id,
        search=search,
        limit=limit,
        offset=offset,
    )
    return Page(
        items=[InputContract.from_model(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/sources/attach", response_model=SourceAttachResponse)
def attach_sources(
    payload: SourceAttachRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> SourceAttachResponse:
    cycle = service.db.get(DiscoveryCycle, payload.cycle_id)
    if cycle is None:
        raise NotFoundError("Discovery cycle not found")

    # Validate every id (and the editor's category scope) before mutating.
    for source_id in payload.source_ids:
        source = service.sources.get(source_id)
        if source is None:
            raise NotFoundError(f"Source {source_id} not found")
        scope.assert_allowed(source.category_id)

    attached = service.attach_to_cycle(cycle=cycle, source_ids=payload.source_ids)
    return SourceAttachResponse(
        attached=len(attached),
        items=[InputContract.from_model(item) for item in attached],
    )


__all__ = ["router"]
