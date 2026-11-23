"""Super Admin endpoints: system-wide overview, audit browsing, LLM usage.

All data is derived from real system tables — no demo numbers.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require_admin
from app.models.content import ContentItem
from app.models.discovery import DiscoveryCycle, Topic
from app.models.editorial import ContentSelection, TopicApproval
from app.models.embeddings import PublishedContent
from app.models.intelligence import AuditEvent, User
from app.models.research import ResearchBrief, ResearchRun
from app.models.workflow import LLMUsage, WorkflowRun
from app.services.workflows import WorkflowStatus

router = APIRouter(prefix="/admin", tags=["admin"])


class _Count(BaseModel):
    key: str
    count: int


class AdminOverview(BaseModel):
    users: list[_Count]
    cycles: list[_Count]
    topics: list[_Count]
    content_items: list[_Count]
    approvals: list[_Count]
    selections: list[_Count]
    research_runs: list[_Count]
    research_briefs: int
    workflows: list[_Count]
    publications: list[_Count]
    published_archive: int
    llm_usage: dict[str, float | int | None]


class AuditEventRead(BaseModel):
    id: uuid.UUID
    event_type: str
    entity_type: str
    entity_id: uuid.UUID | None
    actor: str
    details: dict
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventRead]
    total: int


class LLMUsageRead(BaseModel):
    id: uuid.UUID
    provider: str
    model: str
    prompt_name: str | None
    prompt_version: int | None
    input_tokens: int | None
    output_tokens: int | None
    request_duration_ms: int | None
    estimated_cost_usd: float | None
    created_at: datetime


class LLMUsagePage(BaseModel):
    items: list[LLMUsageRead]
    total: int
    totals: dict[str, float | int | None]


class FailedWorkflowRead(BaseModel):
    id: uuid.UUID
    workflow_type: str
    status: str
    error_message: str | None
    attempts: int
    max_attempts: int
    discovery_cycle_id: uuid.UUID | None
    created_at: datetime
    completed_at: datetime | None


class FailedJobRead(BaseModel):
    id: uuid.UUID
    content_item_id: uuid.UUID
    channel: str
    status: str
    attempts: int
    max_attempts: int
    last_error: str | None
    target_channel: str | None
    created_at: datetime
    updated_at: datetime


class FailureEventRead(BaseModel):
    id: uuid.UUID
    event_type: str
    entity_type: str
    entity_id: uuid.UUID | None
    actor: str
    details: dict
    created_at: datetime


class ErrorCenterPage(BaseModel):
    """Everything that failed, from three sources of truth: the workflow
    queue, the publishing outbox and the audit trail. No demo numbers."""

    failed_workflows: list[FailedWorkflowRead]
    failed_jobs: list[FailedJobRead]
    failure_events: list[FailureEventRead]
    counts: dict[str, int]


def _grouped_counts(db: Session, model, column) -> list[_Count]:
    rows = db.execute(select(column, func.count()).group_by(column)).all()
    return [_Count(key=str(value), count=int(count)) for value, count in rows]


@router.get("/overview", response_model=AdminOverview)
def overview(
    db: DbSession,
    _guard: Annotated[None, Depends(require_admin)],
) -> AdminOverview:
    from app.models.content import ContentPackage  # noqa: F401  (import for clarity)

    llm_totals = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(LLMUsage.input_tokens), 0),
            func.coalesce(func.sum(LLMUsage.output_tokens), 0),
            func.coalesce(func.sum(LLMUsage.request_duration_ms), 0),
            func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0),
        )
    ).one()

    publication_rows = db.execute(
        select(ContentItem.publication_status, func.count()).group_by(ContentItem.publication_status)
    ).all()

    workflow_rows = _grouped_counts(db, WorkflowRun, WorkflowRun.status)
    queue_pending = int(
        db.scalar(
            select(func.count()).select_from(WorkflowRun).where(WorkflowRun.status == WorkflowStatus.PENDING.value)
        )
        or 0
    )

    return AdminOverview(
        users=_grouped_counts(db, User, User.role),
        cycles=_grouped_counts(db, DiscoveryCycle, DiscoveryCycle.status),
        topics=_grouped_counts(db, Topic, Topic.status),
        content_items=_grouped_counts(db, ContentItem, ContentItem.status),
        approvals=_grouped_counts(db, TopicApproval, TopicApproval.decision),
        selections=_grouped_counts(db, ContentSelection, ContentSelection.selection_type),
        research_runs=_grouped_counts(db, ResearchRun, ResearchRun.status),
        research_briefs=int(db.scalar(select(func.count()).select_from(ResearchBrief)) or 0),
        workflows=workflow_rows,
        publications=[_Count(key=str(value), count=int(count)) for value, count in publication_rows],
        published_archive=int(db.scalar(select(func.count()).select_from(PublishedContent)) or 0),
        llm_usage={
            "requests": int(llm_totals[0]),
            "input_tokens": int(llm_totals[1]),
            "output_tokens": int(llm_totals[2]),
            "duration_ms_total": int(llm_totals[3]),
            "estimated_cost_usd": float(llm_totals[4]),
            "queue_pending": queue_pending,
        },
    )


@router.get("/audit-events", response_model=AuditPage)
def audit_events(
    db: DbSession,
    _guard: Annotated[None, Depends(require_admin)],
    event_type: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AuditPage:
    base = select(AuditEvent)
    if event_type:
        base = base.where(AuditEvent.event_type == event_type)
    if entity_type:
        base = base.where(AuditEvent.entity_type == entity_type)
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = db.scalars(base.order_by(AuditEvent.created_at.desc()).limit(limit).offset(offset)).all()
    return AuditPage(
        items=[
            AuditEventRead(
                id=event.id,
                event_type=event.event_type,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                actor=event.actor,
                details=event.details or {},
                created_at=event.created_at,
            )
            for event in rows
        ],
        total=total,
    )


@router.get("/llm-usage", response_model=LLMUsagePage)
def llm_usage(
    db: DbSession,
    _guard: Annotated[None, Depends(require_admin)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> LLMUsagePage:
    total = int(db.scalar(select(func.count()).select_from(LLMUsage)) or 0)
    rows = db.scalars(select(LLMUsage).order_by(LLMUsage.created_at.desc()).limit(limit).offset(offset)).all()
    totals = db.execute(
        select(
            func.coalesce(func.sum(LLMUsage.input_tokens), 0),
            func.coalesce(func.sum(LLMUsage.output_tokens), 0),
            func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0),
        )
    ).one()
    return LLMUsagePage(
        items=[
            LLMUsageRead(
                id=row.id,
                provider=row.provider,
                model=row.model,
                prompt_name=row.prompt_name,
                prompt_version=row.prompt_version,
                input_tokens=row.input_tokens,
                output_tokens=row.output_tokens,
                request_duration_ms=row.request_duration_ms,
                estimated_cost_usd=row.estimated_cost_usd,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        totals={
            "input_tokens": int(totals[0]),
            "output_tokens": int(totals[1]),
            "estimated_cost_usd": float(totals[2]),
        },
    )


@router.get("/errors", response_model=ErrorCenterPage)
def error_center(
    db: DbSession,
    _guard: Annotated[None, Depends(require_admin)],
    limit: int = Query(default=20, ge=1, le=100),
) -> ErrorCenterPage:
    """Error Center (OBS-05): failed workflows, failed publishing jobs and
    failure audit events in one place, newest first."""

    from app.models.publishing import PublishingJob

    failed_workflows = db.scalars(
        select(WorkflowRun)
        .where(WorkflowRun.status == WorkflowStatus.FAILED.value)
        .order_by(WorkflowRun.completed_at.desc().nullslast(), WorkflowRun.created_at.desc())
        .limit(limit)
    ).all()
    failed_jobs = db.scalars(
        select(PublishingJob)
        .where(PublishingJob.status == "failed")
        .order_by(PublishingJob.updated_at.desc())
        .limit(limit)
    ).all()
    failure_events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.event_type.like("%failed%"))
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    ).all()

    return ErrorCenterPage(
        failed_workflows=[
            FailedWorkflowRead(
                id=run.id,
                workflow_type=run.workflow_type,
                status=run.status,
                error_message=run.error_message,
                attempts=run.attempts,
                max_attempts=run.max_attempts,
                discovery_cycle_id=run.discovery_cycle_id,
                created_at=run.created_at,
                completed_at=run.completed_at,
            )
            for run in failed_workflows
        ],
        failed_jobs=[
            FailedJobRead(
                id=job.id,
                content_item_id=job.content_item_id,
                channel=job.channel,
                status=job.status,
                attempts=job.attempts,
                max_attempts=job.max_attempts,
                last_error=job.last_error,
                target_channel=job.target_channel,
                created_at=job.created_at,
                updated_at=job.updated_at,
            )
            for job in failed_jobs
        ],
        failure_events=[
            FailureEventRead(
                id=event.id,
                event_type=event.event_type,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                actor=event.actor,
                details=event.details or {},
                created_at=event.created_at,
            )
            for event in failure_events
        ],
        counts={
            "failed_workflows": int(
                db.scalar(
                    select(func.count())
                    .select_from(WorkflowRun)
                    .where(WorkflowRun.status == WorkflowStatus.FAILED.value)
                )
                or 0
            ),
            "failed_jobs": int(
                db.scalar(select(func.count()).select_from(PublishingJob).where(PublishingJob.status == "failed")) or 0
            ),
            "failure_events": int(
                db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.event_type.like("%failed%")))
                or 0
            ),
        },
    )


__all__ = ["router"]
