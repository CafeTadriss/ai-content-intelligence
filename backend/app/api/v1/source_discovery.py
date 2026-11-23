"""Automated discovery settings, runs, RSS feeds and schedule endpoints."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, get_category_scope, get_db, require_editor
from app.core.errors import NotFoundError
from app.domain.discovery import SOURCE_KEYS
from app.models.catalog import Category
from app.models.sources import CategoryDiscoverySetting
from app.repositories.sources import (
    InputSourceRepository,
    SourceDiscoveryRunRepository,
)
from app.schemas.common import Page
from app.schemas.input_contract import InputContract
from app.schemas.source_discovery import (
    DiscoveryScheduleRead,
    DiscoverySettingsRead,
    DiscoverySettingsUpdate,
    KeywordProjection,
    RssFeedCreate,
    RssFeedRead,
    RssFeedUpdate,
    RunDueResponse,
    ScheduleCategoryRead,
    ScheduleOverviewRead,
    SourceDiscoveryRunCreate,
    SourceDiscoveryRunRead,
)
from app.services.discovery_scheduler import run_due
from app.services.discovery_settings import DiscoverySettingsService
from app.services.rss_feeds import RssFeedService
from app.services.source_discovery import SourceDiscoveryService, execute_source_discovery

router = APIRouter(prefix="/discovery", tags=["source-discovery"])


def build_settings_service(db: Annotated[Session, Depends(get_db)]) -> DiscoverySettingsService:
    return DiscoverySettingsService(db)


def build_discovery_service(db: Annotated[Session, Depends(get_db)]) -> SourceDiscoveryService:
    return SourceDiscoveryService(db)


def build_runner() -> Callable[[uuid.UUID], None]:
    """Indirection so tests can replace the background executor."""
    return execute_source_discovery


def build_run_repository(db: Annotated[Session, Depends(get_db)]) -> SourceDiscoveryRunRepository:
    return SourceDiscoveryRunRepository(db)


def build_feed_service(db: Annotated[Session, Depends(get_db)]) -> RssFeedService:
    return RssFeedService(db)


def build_source_repository(db: Annotated[Session, Depends(get_db)]) -> InputSourceRepository:
    return InputSourceRepository(db)


SettingsServiceDep = Annotated[DiscoverySettingsService, Depends(build_settings_service)]
DiscoveryServiceDep = Annotated[SourceDiscoveryService, Depends(build_discovery_service)]
RunnerDep = Annotated[Callable[[uuid.UUID], None], Depends(build_runner)]
RunRepositoryDep = Annotated[SourceDiscoveryRunRepository, Depends(build_run_repository)]
FeedServiceDep = Annotated[RssFeedService, Depends(build_feed_service)]
SourceRepositoryDep = Annotated[InputSourceRepository, Depends(build_source_repository)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _active_category(service: DiscoverySettingsService, category_id: uuid.UUID) -> Category:
    category = service.categories.get(category_id)
    if category is None or not category.is_active:
        raise NotFoundError("Category not found or inactive")
    return category


def _settings_read(
    service: DiscoverySettingsService,
    setting: CategoryDiscoverySetting,
) -> DiscoverySettingsRead:
    category = setting.category
    sources = {
        key: {"enabled": bool(((setting.sources or {}).get(key) or {}).get("enabled", True))} for key in SOURCE_KEYS
    }
    return DiscoverySettingsRead(
        category_id=setting.category_id,
        category_slug=category.slug,
        category_name=category.name,
        enabled=setting.enabled,
        languages=list(setting.languages or []),
        keywords=[KeywordProjection.model_validate(keyword) for keyword in service.keywords_for(setting)],
        sources=sources,
        domains=list(setting.domains or []),
        schedule=DiscoveryScheduleRead(
            frequency=setting.schedule_frequency,
            interval_hours=setting.schedule_interval_hours,
            last_run_at=setting.last_run_at,
            next_run_at=service.next_run_at(setting),
            due=service.is_due(setting),
        ),
        max_results=setting.max_results,
        lookback_days=setting.lookback_days,
    )


@router.get("/settings", response_model=list[DiscoverySettingsRead])
def list_settings(service: SettingsServiceDep, scope: ScopeDep) -> list[DiscoverySettingsRead]:
    if scope.is_scoped:
        categories = service.categories.list(active_only=True, category_ids=scope.allowed_ids or [])
        return [_settings_read(service, setting) for setting in service.list_for_categories(categories=categories)]
    return [_settings_read(service, setting) for setting in service.list_for_categories()]


@router.get("/settings/{category_id}", response_model=DiscoverySettingsRead)
def get_settings(category_id: uuid.UUID, service: SettingsServiceDep, scope: ScopeDep) -> DiscoverySettingsRead:
    scope.assert_allowed(category_id)
    category = _active_category(service, category_id)
    return _settings_read(service, service.get_or_create(category))


@router.put("/settings/{category_id}", response_model=DiscoverySettingsRead)
def update_settings(
    category_id: uuid.UUID,
    payload: DiscoverySettingsUpdate,
    service: SettingsServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> DiscoverySettingsRead:
    # Managers of the category configure their own discovery settings.
    scope.assert_allowed(category_id)
    category = _active_category(service, category_id)
    return _settings_read(service, service.update(category, payload))


@router.get("/runs", response_model=Page[SourceDiscoveryRunRead])
def list_runs(
    repository: RunRepositoryDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[SourceDiscoveryRunRead]:
    items, total = repository.list(limit=limit, offset=offset)
    return Page[SourceDiscoveryRunRead](
        items=[SourceDiscoveryRunRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/runs", response_model=SourceDiscoveryRunRead, status_code=202)
def create_run(
    payload: SourceDiscoveryRunCreate,
    background_tasks: BackgroundTasks,
    service: DiscoveryServiceDep,
    runner: RunnerDep,
    scope: ScopeDep,
) -> SourceDiscoveryRunRead:
    category_ids = list(payload.category_ids)
    if scope.is_scoped:
        # Scoped managers only ever trigger runs for their own categories;
        # an empty payload means "all categories", which is narrowed to scope.
        if category_ids:
            for category_id in category_ids:
                scope.assert_allowed(category_id)
        else:
            category_ids = scope.allowed_ids or []
    run = service.create_run(
        category_ids=category_ids,
        sources=payload.sources,
        trigger=payload.trigger,
    )
    background_tasks.add_task(runner, run.id)
    return SourceDiscoveryRunRead.model_validate(run)


@router.get("/runs/{run_id}", response_model=SourceDiscoveryRunRead)
def get_run(run_id: uuid.UUID, repository: RunRepositoryDep) -> SourceDiscoveryRunRead:
    run = repository.get(run_id)
    if run is None:
        raise NotFoundError("Discovery run not found")
    return SourceDiscoveryRunRead.model_validate(run)


@router.get("/runs/{run_id}/sources", response_model=Page[InputContract])
def list_run_sources(
    run_id: uuid.UUID,
    run_repository: RunRepositoryDep,
    source_repository: SourceRepositoryDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[InputContract]:
    run = run_repository.get(run_id)
    if run is None:
        raise NotFoundError("Discovery run not found")
    items, total = source_repository.list_by_run_label(run.label, limit=limit, offset=offset)
    return Page[InputContract](
        items=[InputContract.from_model(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/rss-feeds", response_model=Page[RssFeedRead])
def list_rss_feeds(
    service: FeedServiceDep,
    scope: ScopeDep,
    category_id: uuid.UUID | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[RssFeedRead]:
    if scope.is_scoped:
        if category_id is not None:
            scope.assert_allowed(category_id)
        items, total = service.feeds.list(
            category_id=category_id,
            category_ids=scope.allowed_ids or [],
            limit=limit,
            offset=offset,
        )
    else:
        items, total = service.list(category_id=category_id, limit=limit, offset=offset)
    return Page[RssFeedRead](
        items=[RssFeedRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/rss-feeds", response_model=RssFeedRead, status_code=201)
def create_rss_feed(payload: RssFeedCreate, service: FeedServiceDep, scope: ScopeDep) -> RssFeedRead:
    scope.assert_allowed(payload.category_id)
    return RssFeedRead.model_validate(service.create(payload))


@router.patch("/rss-feeds/{feed_id}", response_model=RssFeedRead)
def update_rss_feed(
    feed_id: uuid.UUID,
    payload: RssFeedUpdate,
    service: FeedServiceDep,
    scope: ScopeDep,
) -> RssFeedRead:
    feed = service.feeds.get(feed_id)
    if feed is None:
        raise NotFoundError("RSS feed not found")
    scope.assert_allowed(feed.category_id)
    return RssFeedRead.model_validate(service.update(feed_id, payload))


@router.delete("/rss-feeds/{feed_id}", status_code=204)
def delete_rss_feed(feed_id: uuid.UUID, service: FeedServiceDep, scope: ScopeDep) -> Response:
    feed = service.feeds.get(feed_id)
    if feed is None:
        raise NotFoundError("RSS feed not found")
    scope.assert_allowed(feed.category_id)
    service.delete(feed_id)
    return Response(status_code=204)


@router.get("/schedule", response_model=ScheduleOverviewRead)
def schedule_overview(service: SettingsServiceDep, scope: ScopeDep) -> ScheduleOverviewRead:
    entries = service.schedule_overview()
    if scope.is_scoped:
        allowed = set(scope.allowed_ids or [])
        entries = [entry for entry in entries if entry.get("category_id") in allowed]
    return ScheduleOverviewRead(categories=[ScheduleCategoryRead(**entry) for entry in entries])


@router.post("/schedule/run-due", response_model=RunDueResponse, status_code=202)
def run_due_now(
    service: SettingsServiceDep,
    background_tasks: BackgroundTasks,
    runner: RunnerDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> RunDueResponse:
    # Scheduler-equivalent trigger: executes every due setting regardless of
    # caller scope; each run only touches its own category's data.
    runs, skipped = run_due(service.db)
    for run in runs:
        background_tasks.add_task(runner, run.id)
    return RunDueResponse(
        runs=[SourceDiscoveryRunRead.model_validate(run) for run in runs],
        skipped=skipped,
    )


__all__ = [
    "build_discovery_service",
    "build_feed_service",
    "build_runner",
    "build_settings_service",
    "router",
]
