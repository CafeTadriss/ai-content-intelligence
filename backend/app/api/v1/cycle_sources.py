"""Cycle input endpoints: manual sources and on-demand input tools.

These endpoints are the HTTP surface behind the cycle discovery page. They call
the same functions the MCP server exposes, so the UI and an agent behave
identically.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db, require_editor
from app.repositories.sources import InputSourceRepository
from app.schemas.cycle_sources import (
    CycleSourceCreate,
    CycleSourceRead,
    CycleToolRequest,
    CycleToolResponse,
)
from app.schemas.input_contract import InputContract
from app.services.cycle_sources import CycleSourceService

router = APIRouter(tags=["cycle-sources"])


def _service(db: Annotated[Session, Depends(get_db)]) -> CycleSourceService:
    return CycleSourceService(db)


ServiceDep = Annotated[CycleSourceService, Depends(_service)]


def _repo(db: Annotated[Session, Depends(get_db)]) -> InputSourceRepository:
    return InputSourceRepository(db)


RepoDep = Annotated[InputSourceRepository, Depends(_repo)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


@router.get("/cycles/{cycle_id}/sources", response_model=CycleSourceRead)
def list_cycle_sources(
    cycle_id: uuid.UUID,
    repo: RepoDep,
    scope: ScopeDep,
    category_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> CycleSourceRead:
    if scope.is_scoped:
        if category_id is not None:
            scope.assert_allowed(category_id)
        sources, total = repo.list_for_cycle(
            cycle_id,
            category_id=category_id,
            category_ids=scope.allowed_ids or [],
            limit=limit,
            offset=offset,
        )
    else:
        sources, total = repo.list_for_cycle(cycle_id, category_id=category_id, limit=limit, offset=offset)
    return CycleSourceRead(items=[InputContract.from_model(source) for source in sources], total=total)


@router.post("/cycles/{cycle_id}/sources", response_model=CycleSourceRead, status_code=201)
def add_cycle_source(
    cycle_id: uuid.UUID,
    payload: CycleSourceCreate,
    service: ServiceDep,
    repo: RepoDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> CycleSourceRead:
    scope.assert_allowed(payload.category_id)
    outcome = service.add_manual(
        cycle_id=cycle_id,
        category_id=payload.category_id,
        url=payload.url,
        text=payload.text,
        title=payload.title,
        note=payload.note,
        tags=payload.tags,
    )
    # Return the full attached list so the caller can refresh in one round-trip.
    sources, total = repo.list_for_cycle(
        cycle_id,
        category_ids=scope.allowed_ids if scope.is_scoped else None,
    )
    if outcome.source.id not in {source.id for source in sources}:
        sources = [outcome.source, *sources]
        total += 1
    return CycleSourceRead(items=[InputContract.from_model(source) for source in sources], total=total)


@router.post("/cycles/{cycle_id}/tools", response_model=CycleToolResponse)
def run_cycle_tool(
    cycle_id: uuid.UUID,
    payload: CycleToolRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> CycleToolResponse:
    """Run one input tool and attach its results to the cycle as priority 2."""
    scope.assert_allowed(payload.category_id)
    from app.mcp.tools.inputs import rss_fetch, web_search, youtube_search

    try:
        if payload.tool == "rss":
            feed = rss_fetch(payload.feed_url or "", max_items=payload.max_results)
            results = feed.get("items", [])
        elif payload.tool == "youtube":
            results = youtube_search(payload.query or "", max_results=payload.max_results)
        else:
            results = web_search(payload.query or "", max_results=payload.max_results)
    except Exception as exc:
        return CycleToolResponse(tool=payload.tool, results=[], created=0, error=str(exc)[:500])

    created = service.ingest_tool_results(
        cycle_id=cycle_id,
        category_id=payload.category_id,
        results=results,
        provider=payload.tool,
        limit=payload.max_results,
    )
    return CycleToolResponse(tool=payload.tool, results=results[:50], created=created)


__all__ = ["router"]
