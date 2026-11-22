"""Research endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_editor
from app.core.errors import NotFoundError
from app.models.enums import WorkflowType
from app.models.research import ResearchBrief
from app.repositories.discovery import TopicRepository
from app.repositories.research import ResearchRepository
from app.schemas.research import (
    ResearchBriefRead,
    ResearchProgressRead,
    ResearchRunRead,
    ResearchSourceRead,
)
from app.schemas.workflows import WorkflowRead, WorkflowStartResponse
from app.services.dispatch import dispatch_workflow
from app.services.research import ResearchService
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
def get_research_progress(cycle_id: uuid.UUID, service: ServiceDep) -> ResearchProgressRead:
    progress = service.progress(cycle_id)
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
def list_research_briefs(cycle_id: uuid.UUID, repo: ResearchRepoDep) -> list[ResearchBriefRead]:
    return [_brief_read(brief) for brief in repo.briefs_for_cycle(cycle_id)]


@router.get("/topics/{topic_id}/research-brief", response_model=ResearchBriefRead)
def get_topic_research_brief(
    topic_id: uuid.UUID,
    repo: ResearchRepoDep,
    version: int | None = Query(default=None, ge=1),
) -> ResearchBriefRead:
    brief = (
        repo.get_brief_by_version(topic_id, version) if version is not None else repo.latest_brief_for_topic(topic_id)
    )
    if brief is None:
        raise NotFoundError("Research brief not found for this topic")
    return _brief_read(brief)


@router.get("/topics/{topic_id}/research-runs", response_model=list[ResearchRunRead])
def list_topic_research_runs(topic_id: uuid.UUID, repo: ResearchRepoDep) -> list[ResearchRunRead]:
    return [ResearchRunRead.model_validate(run) for run in repo.list_runs_for_topic(topic_id)]


@router.get("/research/runs/{run_id}/sources", response_model=list[ResearchSourceRead])
def list_run_sources(run_id: uuid.UUID, repo: ResearchRepoDep) -> list[ResearchSourceRead]:
    return [ResearchSourceRead.model_validate(source) for source in repo.list_sources(run_id)]


@router.get("/research/sources/{source_id}", response_model=ResearchSourceRead)
def get_research_source(source_id: uuid.UUID, repo: ResearchRepoDep) -> ResearchSourceRead:
    source = repo.get_source(source_id)
    if source is None:
        raise NotFoundError("Research source not found")
    return ResearchSourceRead.model_validate(source)
