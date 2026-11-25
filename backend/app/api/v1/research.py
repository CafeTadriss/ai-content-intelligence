"""Research endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CategoryScope, assert_topic_allowed, get_category_scope, get_db, require_editor
from app.core.errors import NotFoundError
from app.models.enums import WorkflowType
from app.models.research import ResearchBrief
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository
from app.repositories.research import ResearchRepository
from app.schemas.research import (
    ResearchBriefRead,
    ResearchCycleGapsRead,
    ResearchCyclePlanRead,
    ResearchGapItem,
    ResearchProgressRead,
    ResearchRunRead,
    ResearchSourceRead,
    ResearchTopicGapsRead,
)
from app.schemas.workflows import WorkflowRead, WorkflowStartResponse
from app.services.dispatch import dispatch_workflow
from app.services.research import ResearchService
from app.services.research_planner import ResearchPlanner
from app.services.workflows import WorkflowService

router = APIRouter(tags=["research"])


def _service(db: Annotated[Session, Depends(get_db)]) -> ResearchService:
    from app.services.research_factory import build_progress_research_service

    return build_progress_research_service(db)


ServiceDep = Annotated[ResearchService, Depends(_service)]


def _workflow_service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


WorkflowServiceDep = Annotated[WorkflowService, Depends(_workflow_service)]


def _research_repo(db: Annotated[Session, Depends(get_db)]) -> ResearchRepository:
    return ResearchRepository(db)


ResearchRepoDep = Annotated[ResearchRepository, Depends(_research_repo)]


def _topic_repo(db: Annotated[Session, Depends(get_db)]) -> TopicRepository:
    return TopicRepository(db)


TopicRepoDep = Annotated[TopicRepository, Depends(_topic_repo)]

ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _brief_read(brief: ResearchBrief) -> ResearchBriefRead:
    topic = brief.topic
    return ResearchBriefRead(
        id=brief.id,
        topic_id=brief.topic_id,
        topic_title=topic.title if topic else "",
        category_slug=topic.category.slug if topic and topic.category else "",
        research_run_id=brief.research_run_id,
        version=brief.version,
        summary=brief.summary,
        why_matters=brief.why_matters,
        key_facts=brief.key_facts,
        claims=brief.claims,
        evidence=brief.evidence,
        examples=brief.examples,
        statistics=brief.statistics,
        audience_questions=brief.audience_questions,
        content_angle=brief.content_angle,
        course_reference=brief.course_reference,
        sources=brief.sources,
        structured_data=brief.structured_data,
        validation_status=brief.validation_status,
        limitations=brief.limitations,
        created_at=brief.created_at,
        updated_at=brief.updated_at,
    )


@router.post(
    "/cycles/{cycle_id}/research/start",
    response_model=WorkflowStartResponse,
    status_code=202,
)
def start_research(
    cycle_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    service: WorkflowServiceDep,
    force: bool = Query(default=False),
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> WorkflowStartResponse:
    workflow = service.enqueue_research(cycle_id, force=force)
    dispatch_workflow(background_tasks, workflow.id, WorkflowType.RESEARCH.value)
    return WorkflowStartResponse(workflow_id=workflow.id, status=workflow.status)


@router.get("/cycles/{cycle_id}/research", response_model=ResearchProgressRead)
def get_research_progress(
    cycle_id: uuid.UUID,
    service: ServiceDep,
    scope: ScopeDep,
) -> ResearchProgressRead:
    progress = service.progress(cycle_id, category_ids=scope.allowed_ids if scope.is_scoped else None)
    workflow = progress.get("workflow")
    return ResearchProgressRead(
        cycle_id=progress["cycle_id"],
        total_approved=progress["total_approved"],
        completed=progress["completed"],
        partial=progress["partial"],
        failed=progress["failed"],
        pending=progress["pending"],
        topics=progress["topics"],
        workflow=WorkflowRead.model_validate(workflow) if workflow else None,
    )


@router.get("/cycles/{cycle_id}/research/briefs", response_model=list[ResearchBriefRead])
def list_research_briefs(cycle_id: uuid.UUID, repo: ResearchRepoDep, scope: ScopeDep) -> list[ResearchBriefRead]:
    briefs = repo.briefs_for_cycle(cycle_id, category_ids=scope.allowed_ids if scope.is_scoped else None)
    return [_brief_read(brief) for brief in briefs]


@router.get("/topics/{topic_id}/research-brief", response_model=ResearchBriefRead)
def get_topic_research_brief(
    topic_id: uuid.UUID,
    repo: ResearchRepoDep,
    scope: ScopeDep,
    version: int | None = Query(default=None, ge=1),
) -> ResearchBriefRead:
    assert_topic_allowed(scope, repo.db, topic_id)
    brief = (
        repo.get_brief_by_version(topic_id, version) if version is not None else repo.latest_brief_for_topic(topic_id)
    )
    if brief is None:
        raise NotFoundError("Research brief not found for this topic")
    return _brief_read(brief)


@router.get("/topics/{topic_id}/research-runs", response_model=list[ResearchRunRead])
def list_topic_research_runs(topic_id: uuid.UUID, repo: ResearchRepoDep, scope: ScopeDep) -> list[ResearchRunRead]:
    assert_topic_allowed(scope, repo.db, topic_id)
    return [ResearchRunRead.model_validate(run) for run in repo.list_runs_for_topic(topic_id)]


@router.get("/research/runs/{run_id}/sources", response_model=list[ResearchSourceRead])
def list_run_sources(run_id: uuid.UUID, repo: ResearchRepoDep, scope: ScopeDep) -> list[ResearchSourceRead]:
    run = repo.get_run(run_id)
    if run is None:
        raise NotFoundError("Research run not found")
    assert_topic_allowed(scope, repo.db, run.topic_id)
    return [ResearchSourceRead.model_validate(source) for source in repo.list_sources(run_id)]


@router.get("/research/sources/{source_id}", response_model=ResearchSourceRead)
def get_research_source(source_id: uuid.UUID, repo: ResearchRepoDep, scope: ScopeDep) -> ResearchSourceRead:
    source = repo.get_source(source_id)
    if source is None:
        raise NotFoundError("Research source not found")
    run = repo.get_run(source.research_run_id)
    assert_topic_allowed(scope, repo.db, run.topic_id if run else None)
    return ResearchSourceRead.model_validate(source)


# ------------------------------------------------------------------ Phase 5


def _planner(db: Annotated[Session, Depends(get_db)]) -> ResearchPlanner:
    return ResearchPlanner(db)


PlannerDep = Annotated[ResearchPlanner, Depends(_planner)]


def _cycle_repo(db: Annotated[Session, Depends(get_db)]) -> DiscoveryCycleRepository:
    return DiscoveryCycleRepository(db)


CycleRepoDep = Annotated[DiscoveryCycleRepository, Depends(_cycle_repo)]


def _require_cycle(
    cycle_id: uuid.UUID,
    repo: CycleRepoDep,
    scope: ScopeDep,
):
    from app.models.discovery import DiscoveryCycle

    cycle = repo.get(cycle_id)
    if cycle is None:
        raise NotFoundError("Discovery cycle not found")
    assert isinstance(cycle, DiscoveryCycle)
    return cycle


@router.get("/cycles/{cycle_id}/research/plan", response_model=ResearchCyclePlanRead)
def get_research_plan(
    cycle_id: uuid.UUID,
    planner: PlannerDep,
    scope: ScopeDep,
    cycle: Annotated[Any, Depends(_require_cycle)],
) -> ResearchCyclePlanRead:
    """Read-only preview of the progressive research pipeline for this cycle."""
    return ResearchCyclePlanRead.model_validate(planner.build_cycle_plan(cycle_id))


@router.post("/cycles/{cycle_id}/research/gaps", response_model=ResearchCycleGapsRead)
def analyze_research_gaps(
    cycle_id: uuid.UUID,
    planner: PlannerDep,
    repo: ResearchRepoDep,
    scope: ScopeDep,
    cycle: Annotated[Any, Depends(_require_cycle)],
) -> ResearchCycleGapsRead:
    """Analyse persisted evidence per approved topic; no network calls."""
    topics = TopicRepository(repo.db).list_approved(
        cycle_id, category_ids=scope.allowed_ids if scope.is_scoped else None
    )
    items: list[ResearchTopicGapsRead] = []
    for topic in topics:
        run = repo.latest_run_for_topic(topic.id)
        brief = repo.latest_brief_for_topic(topic.id)
        if run is None:
            items.append(
                ResearchTopicGapsRead(
                    topic_id=topic.id,
                    title=topic.title,
                    brief_version=brief.version if brief else None,
                    has_run=False,
                )
            )
            continue
        analysis = planner.analyze_run_gaps(run)
        items.append(
            ResearchTopicGapsRead(
                topic_id=topic.id,
                title=topic.title,
                brief_version=brief.version if brief else None,
                has_run=True,
                evidence=analysis["evidence"],
                gaps=[ResearchGapItem.model_validate(gap) for gap in analysis["gaps"]],
                supplementary_cap=analysis["supplementary_cap"],
            )
        )
    return ResearchCycleGapsRead(cycle_id=cycle_id, approved_topics=len(topics), topics=items)
