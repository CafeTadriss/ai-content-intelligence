"""Discovery cycle and topic endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db, require_editor
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.catalog import Category
from app.models.discovery import DiscoveryCycle
from app.models.enums import DiscoveryCycleStatus, WorkflowStatus, WorkflowType
from app.models.workflow import WorkflowRun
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
from app.services.cycle_access import assert_cycle_allowed, cycle_visibility_filter
from app.services.cycle_overview import CycleOverviewService
from app.services.discovery import DiscoveryService
from app.services.dispatch import dispatch_workflow
from app.services.notifications import NotificationService, emit_safely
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
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> DiscoveryCycle:
    """Create a cycle inside one workspace.

    Scoped managers must name a category they manage (or have exactly one, in
    which case it is implied). The backend restricts the cycle targets to that
    category, so a scoped user can never start discovery for another workspace
    by crafting the request body.
    """

    from app.services.runtime_settings import RuntimeSettingsService

    runtime = RuntimeSettingsService(repo.db)
    targets = runtime.discovery_targets()

    category_id = payload.category_id
    if scope.is_scoped:
        allowed = list(scope.allowed_ids or [])
        if category_id is None:
            if len(allowed) != 1:
                raise BusinessRuleError(
                    "انتخاب دسته برای ساخت چرخه الزامی است.",
                    details={"allowed_category_ids": [str(item) for item in allowed]},
                )
            category_id = allowed[0]
        else:
            scope.assert_allowed(category_id)

    category: Category | None = None
    if category_id is not None:
        category = repo.db.get(Category, category_id)
        if category is None:
            raise NotFoundError("Category not found")
        if not category.is_active:
            raise BusinessRuleError("The selected category is inactive.")
        # A workspace cycle only ever targets its own category.
        targets = {
            category.slug: int(
                (payload.category_targets or {}).get(category.slug)
                or targets.get(category.slug)
                or runtime.get("discovery_target_default")
            )
        }

    if payload.category_targets:
        for slug, value in payload.category_targets.items():
            if category is not None and slug != category.slug:
                raise BusinessRuleError(
                    "A workspace cycle cannot target another category.",
                    details={"category_slug": category.slug, "received_slug": slug},
                )
            targets[slug] = int(value)
    if payload.target_ai_count:
        targets["ai"] = payload.target_ai_count
    if payload.target_academic_count:
        targets["academic"] = payload.target_academic_count

    principal = scope.principal
    cycle = DiscoveryCycle(
        name=(payload.name or "").strip() or None,
        description=(payload.description or "").strip() or None,
        workspace_category_id=category_id,
        created_by=(principal.username if principal else None),
        target_ai_count=targets.get("ai", runtime.get("discovery_target_ai")),
        target_academic_count=targets.get("academic", runtime.get("discovery_target_academic")),
        category_targets=targets,
    )
    repo.add(cycle)
    repo.db.commit()
    repo.db.refresh(cycle)
    emit_safely(
        lambda: NotificationService(repo.db).notify_roles(
            ["editor", "reviewer"],
            kind="cycle.created",
            title="چرخه محتوا ساخته شد",
            body=f"چرخه «{cycle.name or 'بدون نام'}» آماده دریافت منابع و اجرای کشف است.",
            link=f"/cycles/{cycle.id}",
            category_id=cycle.workspace_category_id,
            cycle_id=cycle.id,
            dedupe_key=f"cycle-created:{cycle.id}",
        )
    )
    return cycle


@router.get("/cycles", response_model=Page[DiscoveryCycleRead])
def list_cycles(
    repo: CycleRepoDep,
    scope: ScopeDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[DiscoveryCycleRead]:
    items, total = repo.list(
        limit=limit,
        offset=offset,
        scope_filter=cycle_visibility_filter(scope),
    )
    return Page[DiscoveryCycleRead](
        items=[DiscoveryCycleRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/cycles/overview", response_model=Page[CycleOverviewRead])
def list_cycle_overviews(
    overview: OverviewDep,
    scope: ScopeDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[CycleOverviewRead]:
    """Cycles plus real counters for the management list and cards."""
    category_ids = list(scope.allowed_ids) if scope.is_scoped else None
    items, total = overview.list(
        limit=limit,
        offset=offset,
        scope_filter=cycle_visibility_filter(scope),
        category_ids=category_ids,
    )
    return Page[CycleOverviewRead](items=items, total=total, limit=limit, offset=offset)


@router.get("/cycles/{cycle_id}/overview", response_model=CycleOverviewRead)
def get_cycle_overview(cycle_id: uuid.UUID, overview: OverviewDep, scope: ScopeDep) -> CycleOverviewRead:
    item = overview.get(
        cycle_id,
        scope_filter=cycle_visibility_filter(scope),
        category_ids=list(scope.allowed_ids) if scope.is_scoped else None,
    )
    if item is None:
        cycle = overview.db.get(DiscoveryCycle, cycle_id)
        if cycle is not None:
            assert_cycle_allowed(scope, overview.db, cycle)
        raise NotFoundError("Discovery cycle not found")
    return item


@router.get("/cycles/{cycle_id}", response_model=DiscoveryCycleRead)
def get_cycle(cycle_id: uuid.UUID, repo: CycleRepoDep, scope: ScopeDep) -> DiscoveryCycle:
    cycle = repo.get(cycle_id)
    if cycle is None:
        raise NotFoundError("Discovery cycle not found")
    assert_cycle_allowed(scope, repo.db, cycle)
    return cycle


@router.delete("/cycles/{cycle_id}", status_code=204)
def delete_cycle(
    cycle_id: uuid.UUID,
    repo: CycleRepoDep,
    scope: ScopeDep,
    response: Response,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> Response:
    """Delete a cycle and all of its downstream rows.

    Idempotent: deleting an already-deleted cycle returns 204. A cycle with a
    pending/running workflow is refused with a business-rule error so an active
    job can never write into rows that are being removed. Sources are kept
    (their cycle link is ``SET NULL``).
    """

    cycle = repo.get(cycle_id)
    if cycle is None:
        return Response(status_code=204)
    assert_cycle_allowed(scope, repo.db, cycle)

    active = repo.db.scalar(
        select(WorkflowRun.id).where(
            WorkflowRun.discovery_cycle_id == cycle_id,
            WorkflowRun.status.in_([WorkflowStatus.PENDING.value, WorkflowStatus.RUNNING.value]),
        )
    )
    if active is not None:
        raise BusinessRuleError(
            "این چرخه یک جریان در حال اجرا دارد؛ ابتدا آن را لغو یا تکمیل کنید.",
            details={"workflow_id": str(active)},
        )
    if cycle.status == DiscoveryCycleStatus.RUNNING.value:
        raise BusinessRuleError(
            "چرخه در وضعیت «در حال اجرا» است و حذف آن مجاز نیست.",
        )

    from app.repositories.intelligence import AuditRepository

    actor = scope.principal.username if scope.principal else "system"
    AuditRepository(repo.db).add(
        event_type="discovery_cycle_deleted",
        entity_type="discovery_cycle",
        entity_id=cycle.id,
        actor=actor,
        details={
            "name": cycle.name,
            "workspace_category_id": str(cycle.workspace_category_id) if cycle.workspace_category_id else None,
        },
    )
    repo.db.delete(cycle)
    repo.db.commit()
    return Response(status_code=204)


@router.post(
    "/cycles/{cycle_id}/discovery/start",
    response_model=WorkflowStartResponse,
    status_code=202,
)
def start_discovery(
    cycle_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    service: WorkflowServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> WorkflowStartResponse:
    cycle = service.cycles.get(cycle_id)
    if cycle is None:
        raise NotFoundError("Discovery cycle not found")
    assert_cycle_allowed(scope, service.db, cycle)
    # Bind a legacy shared cycle to the caller's only workspace before discovery
    # targets are snapshotted, so a scoped manager cannot fan out into another
    # category through a legacy cycle.
    if scope.is_scoped and cycle.workspace_category_id is None and len(scope.allowed_ids or []) == 1:
        cycle.workspace_category_id = scope.allowed_ids[0]
        service.db.commit()
    workflow = service.enqueue_discovery(cycle_id)
    dispatch_workflow(background_tasks, workflow.id, WorkflowType.DISCOVERY.value)
    return WorkflowStartResponse(workflow_id=workflow.id, status=workflow.status)


@router.get("/cycles/{cycle_id}/discovery", response_model=DiscoveryProgressRead)
def get_discovery_progress(
    cycle_id: uuid.UUID,
    service: DiscoveryServiceDep,
    scope: ScopeDep,
) -> DiscoveryProgressRead:
    from app.core.errors import NotFoundError as _NotFound

    cycle = service.db.get(DiscoveryCycle, cycle_id)
    if cycle is None:
        raise _NotFound("Discovery cycle not found")
    assert_cycle_allowed(scope, service.db, cycle)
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
