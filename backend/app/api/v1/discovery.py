"""Discovery cycle and topic endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db, require_editor
from app.core.errors import NotFoundError
from app.models.discovery import DiscoveryCycle
from app.models.enums import WorkflowType
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository
from app.schemas.common import Page
from app.schemas.discovery import (
    CycleOverviewRead,
    DiscoveryCycleCreate,
    DiscoveryCycleRead,
    DiscoveryProgressRead,
    TopicRead,
)
from app.schemas.workflows import WorkflowStartResponse
from app.services.cycle_overview import CycleOverviewService
from app.services.discovery import DiscoveryService
from app.services.dispatch import dispatch_workflow
from app.services.workflows import WorkflowService

router = APIRouter(tags=["discovery"])


def _cycle_repo(db: Annotated[Session, Depends(get_db)]) -> DiscoveryCycleRepository:
    return DiscoveryCycleRepository(db)


CycleRepoDep = Annotated[DiscoveryCycleRepository, Depends(_cycle_repo)]


def _topic_repo(db: Annotated[Session, Depends(get_db)]) -> TopicRepository:
    return TopicRepository(db)


TopicRepoDep = Annotated[TopicRepository, Depends(_topic_repo)]


def _workflow_service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


WorkflowServiceDep = Annotated[WorkflowService, Depends(_workflow_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _discovery_service(db: Annotated[Session, Depends(get_db)]) -> DiscoveryService:
    # The search provider is only needed for execution; progress queries never
    # touch it. Build it lazily via a no-op provider to keep reads cheap.
    from app.services.discovery_progress import build_progress_service

    return build_progress_service(db)


DiscoveryServiceDep = Annotated[DiscoveryService, Depends(_discovery_service)]


def _overview_service(db: Annotated[Session, Depends(get_db)]) -> CycleOverviewService:
    return CycleOverviewService(db)


OverviewDep = Annotated[CycleOverviewService, Depends(_overview_service)]


@router.post("/cycles", response_model=DiscoveryCycleRead, status_code=201)
def create_cycle(
    payload: DiscoveryCycleCreate,
    repo: CycleRepoDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> DiscoveryCycle:
    # Cycle creation is a platform-level operation (targets both categories);
    # scoped managers work inside cycles created here or by admins.
    from app.services.runtime_settings import RuntimeSettingsService

    runtime = RuntimeSettingsService(repo.db)
    targets = runtime.discovery_targets()
    if payload.category_targets:
        targets.update({slug: int(value) for slug, value in payload.category_targets.items()})
    if payload.target_ai_count:
        targets["ai"] = payload.target_ai_count
    if payload.target_academic_count:
        targets["academic"] = payload.target_academic_count
    cycle = DiscoveryCycle(
        name=(payload.name or "").strip() or None,
        description=(payload.description or "").strip() or None,
        target_ai_count=targets.get("ai", runtime.get("discovery_target_ai")),
        target_academic_count=targets.get("academic", runtime.get("discovery_target_academic")),
        category_targets=targets,
    )
    repo.add(cycle)
    repo.db.commit()
    repo.db.refresh(cycle)
    return cycle


@router.get("/cycles", response_model=Page[DiscoveryCycleRead])
def list_cycles(
    repo: CycleRepoDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[DiscoveryCycleRead]:
    items, total = repo.list(limit=limit, offset=offset)
    return Page[DiscoveryCycleRead](
        items=[DiscoveryCycleRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/cycles/overview", response_model=Page[CycleOverviewRead])
def list_cycle_overviews(
    overview: OverviewDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[CycleOverviewRead]:
    """Cycles plus real counters for the management list and cards."""
    items, total = overview.list(limit=limit, offset=offset)
    return Page[CycleOverviewRead](items=items, total=total, limit=limit, offset=offset)


@router.get("/cycles/{cycle_id}/overview", response_model=CycleOverviewRead)
def get_cycle_overview(cycle_id: uuid.UUID, overview: OverviewDep) -> CycleOverviewRead:
    item = overview.get(cycle_id)
    if item is None:
        raise NotFoundError("Discovery cycle not found")
    return item


@router.get("/cycles/{cycle_id}", response_model=DiscoveryCycleRead)
def get_cycle(cycle_id: uuid.UUID, repo: CycleRepoDep) -> DiscoveryCycle:
    cycle = repo.get(cycle_id)
    if cycle is None:
        raise NotFoundError("Discovery cycle not found")
    return cycle


@router.post(
    "/cycles/{cycle_id}/discovery/start",
    response_model=WorkflowStartResponse,
    status_code=202,
)
def start_discovery(
    cycle_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    service: WorkflowServiceDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> WorkflowStartResponse:
    workflow = service.enqueue_discovery(cycle_id)
    dispatch_workflow(background_tasks, workflow.id, WorkflowType.DISCOVERY.value)
    return WorkflowStartResponse(workflow_id=workflow.id, status=workflow.status)


@router.get("/cycles/{cycle_id}/discovery", response_model=DiscoveryProgressRead)
def get_discovery_progress(cycle_id: uuid.UUID, service: DiscoveryServiceDep) -> DiscoveryProgressRead:
    from app.core.errors import NotFoundError as _NotFound

    try:
        progress = service.progress(cycle_id)
    except ValueError as exc:
        raise _NotFound("Discovery cycle not found") from exc
    return DiscoveryProgressRead.model_validate(progress)


@router.get("/cycles/{cycle_id}/topics", response_model=Page[TopicRead])
def list_topics(
    cycle_id: uuid.UUID,
    repo: TopicRepoDep,
    scope: ScopeDep,
    category_id: uuid.UUID | None = None,
    status: str | None = None,
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Page[TopicRead]:
    if scope.is_scoped:
        if category_id is not None:
            scope.assert_allowed(category_id)
        items, total = repo.list(
            cycle_id=cycle_id,
            category_id=category_id,
            category_ids=scope.allowed_ids or [],
            status=status,
            search=search,
            limit=limit,
            offset=offset,
        )
    else:
        items, total = repo.list(
            cycle_id=cycle_id,
            category_id=category_id,
            status=status,
            search=search,
            limit=limit,
            offset=offset,
        )
    return Page[TopicRead](
        items=[TopicRead.from_model(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/topics/{topic_id}", response_model=TopicRead)
def get_topic(topic_id: uuid.UUID, repo: TopicRepoDep, scope: ScopeDep) -> TopicRead:
    topic = repo.get(topic_id)
    if topic is None:
        raise NotFoundError("Topic not found")
    scope.assert_allowed(topic.category_id)
    return TopicRead.from_model(topic)
