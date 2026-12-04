"""Telegram publishing endpoints: policies, preview, jobs and execution.

All routes are authenticated and category-scoped. Policy rows are additive: a
category without a row uses the safe default (manual publishing, mandatory final
approval, target from ``TELEGRAM_CHANNEL_USERNAME``). Sending is guarded like
blog publication: queueing needs an editor, the final send needs a reviewer.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    CategoryScope,
    assert_topic_allowed,
    get_category_scope,
    get_db,
    require_admin,
    require_editor,
    require_reviewer,
)
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.catalog import Category
from app.models.content import ContentItem
from app.models.publishing import PublishingJob, PublishingPolicy
from app.services.publishing_channels import (
    ALL_CHANNELS,
    MANUAL_CHANNELS,
    ManualPublishingService,
    channel_capabilities,
)
from app.services.telegram_publishing import JOB_STATUSES, TelegramPublishingService

router = APIRouter(tags=["publishing"])


def _service(db: Annotated[Session, Depends(get_db)]) -> TelegramPublishingService:
    return TelegramPublishingService(db)


ServiceDep = Annotated[TelegramPublishingService, Depends(_service)]

ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


# ------------------------------------------------------------------- models


class PolicyRead(BaseModel):
    id: uuid.UUID | None
    category_id: uuid.UUID
    category_slug: str
    category_name: str
    channel: str
    enabled: bool
    auto_publish: bool
    target_channel: str | None
    configured: bool
    updated_by: str | None
    updated_at: datetime | None


class PolicyUpsert(BaseModel):
    enabled: bool = True
    auto_publish: bool = False
    target_channel: str | None = Field(default=None, max_length=255)
    actor: str = Field(default="editor", max_length=255)


class PreviewRead(BaseModel):
    content_item_id: uuid.UUID
    title: str | None
    category_slug: str
    eligible: bool
    reason: str | None
    policy: dict
    kind: str
    character_count: int
    chunks: list[str] | None = None
    caption: str | None = None
    remainder: list[str] | None = None
    photo_asset_id: str | None = None


class EnqueueRequest(BaseModel):
    scheduled_at: datetime | None = None
    actor: str = Field(default="editor", max_length=255)


class ActorRequest(BaseModel):
    actor: str = Field(default="editor", max_length=255)


class CancelRequest(BaseModel):
    actor: str = Field(default="editor", max_length=255)
    reason: str | None = Field(default=None, max_length=2000)


class AttemptRead(BaseModel):
    id: uuid.UUID
    attempt_number: int
    status: str
    error_code: str | None
    error_message: str | None
    http_status: int | None
    duration_ms: int | None
    created_at: datetime


class MessageRead(BaseModel):
    id: uuid.UUID
    chat_username: str
    message_id: str
    kind: str
    text_preview: str | None
    sent_at: datetime


class JobRead(BaseModel):
    id: uuid.UUID
    content_item_id: uuid.UUID
    channel: str
    status: str
    attempts: int
    max_attempts: int
    scheduled_at: datetime | None
    next_attempt_at: datetime | None
    sent_at: datetime | None
    last_error: str | None
    message_id: str | None
    target_channel: str | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime
    title: str | None
    topic_title: str
    category_id: uuid.UUID | None
    category_slug: str
    category_name: str
    publication_mode: str = "automatic"
    external_reference: str | None = None
    published_by: str | None = None
    note: str | None = None


class JobDetail(JobRead):
    payload: dict
    attempts_log: list[AttemptRead]
    messages: list[MessageRead]


class JobList(BaseModel):
    items: list[JobRead]
    total: int


class BlogPublishingArticleRead(BaseModel):
    """Blog article as shown on the consolidated publishing page."""

    id: uuid.UUID
    title: str
    slug: str
    status: str
    scheduled_at: datetime | None
    published_at: datetime | None
    published_by: str | None
    category_id: uuid.UUID
    category_slug: str
    updated_at: datetime


class PublishingOverviewRead(BaseModel):
    """One aggregated view over every publishing channel."""

    totals: dict[str, int]
    telegram_by_status: dict[str, int]
    blog_by_status: dict[str, int]
    channels: dict[str, dict] = Field(default_factory=dict)
    policies: list[PolicyRead]
    telegram_jobs: list[JobRead]
    manual_jobs: list[JobRead] = Field(default_factory=list)
    blog_articles: list[BlogPublishingArticleRead]


class ChannelCapabilityRead(BaseModel):
    channel: str
    label_fa: str
    delivery: str
    implemented: bool
    description: str


class ManualPublishRequest(BaseModel):
    channel: str
    reference: str = Field(min_length=3, max_length=500)
    actor: str = Field(default="editor", max_length=255)
    note: str | None = Field(default=None, max_length=2000)


# ------------------------------------------------------------------ helpers


def _policy_read(policy: PublishingPolicy | None, category: Category, *, configured: bool) -> PolicyRead:
    return PolicyRead(
        id=policy.id if policy else None,
        category_id=category.id,
        category_slug=category.slug,
        category_name=category.name,
        channel="telegram",
        enabled=policy.enabled if policy else True,
        auto_publish=policy.auto_publish if policy else False,
        target_channel=policy.target_channel if policy else None,
        configured=configured,
        updated_by=policy.updated_by if policy else None,
        updated_at=policy.updated_at if policy else None,
    )


def _job_read(job: PublishingJob) -> JobRead:
    item = job.content_item
    topic = item.topic if item else None
    category = topic.category if topic else None
    return JobRead(
        id=job.id,
        content_item_id=job.content_item_id,
        channel=job.channel,
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        scheduled_at=job.scheduled_at,
        next_attempt_at=job.next_attempt_at,
        sent_at=job.sent_at,
        last_error=job.last_error,
        message_id=job.message_id,
        target_channel=job.target_channel,
        created_by=job.created_by,
        created_at=job.created_at,
        updated_at=job.updated_at,
        title=item.title if item else None,
        topic_title=topic.title if topic else "",
        category_id=category.id if category else None,
        category_slug=category.slug if category else "",
        category_name=category.name if category else "",
        publication_mode=job.publication_mode or "automatic",
        external_reference=job.external_reference,
        published_by=job.published_by,
        note=job.note,
    )


def _job_detail(job: PublishingJob) -> JobDetail:
    base = _job_read(job)
    return JobDetail(
        **base.model_dump(),
        payload=job.payload or {},
        attempts_log=[
            AttemptRead(
                id=attempt.id,
                attempt_number=attempt.attempt_number,
                status=attempt.status,
                error_code=attempt.error_code,
                error_message=attempt.error_message,
                http_status=attempt.http_status,
                duration_ms=attempt.duration_ms,
                created_at=attempt.created_at,
            )
            for attempt in job.attempts_log
        ],
        messages=[
            MessageRead(
                id=message.id,
                chat_username=message.chat_username,
                message_id=message.message_id,
                kind=message.kind,
                text_preview=message.text_preview,
                sent_at=message.sent_at,
            )
            for message in job.messages
        ],
    )


def _assert_item_allowed(service: TelegramPublishingService, scope: CategoryScope, item_id: uuid.UUID) -> None:
    item = service.db.get(ContentItem, item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, service.db, item.topic_id)


def _assert_job_allowed(service: TelegramPublishingService, scope: CategoryScope, job: PublishingJob) -> None:
    item = service.db.get(ContentItem, job.content_item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, service.db, item.topic_id)


# ----------------------------------------------------------------- policies


@router.get("/publishing/policies", response_model=list[PolicyRead])
def list_policies(service: ServiceDep, scope: ScopeDep) -> list[PolicyRead]:
    """The policy matrix: every category with its effective Telegram policy."""

    stmt = select(Category).order_by(Category.name)
    if scope.is_scoped:
        stmt = stmt.where(Category.id.in_(scope.allowed_ids or []))
    categories = list(service.db.scalars(stmt))
    policies = {
        policy.category_id: policy
        for policy in service.list_policies(category_ids=scope.allowed_ids if scope.is_scoped else None)
    }
    return [
        _policy_read(policies.get(category.id), category, configured=category.id in policies)
        for category in categories
    ]


@router.put("/publishing/policies/{category_id}", response_model=PolicyRead)
def upsert_policy(
    category_id: uuid.UUID,
    payload: PolicyUpsert,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_admin)] = None,
) -> PolicyRead:
    scope.assert_allowed(category_id)
    policy = service.upsert_policy(
        category_id=category_id,
        actor=payload.actor,
        enabled=payload.enabled,
        auto_publish=payload.auto_publish,
        target_channel=payload.target_channel,
    )
    category = service.db.get(Category, category_id)
    assert category is not None
    return _policy_read(policy, category, configured=True)


@router.get("/publishing/overview", response_model=PublishingOverviewRead)
def publishing_overview(service: ServiceDep, scope: ScopeDep) -> PublishingOverviewRead:
    """Phase 8: Telegram + Blog publishing in one aggregated read model.

    Read-only over existing tables; the final-approval gates are untouched —
    the counts show exactly how far each piece has progressed through its
    channel's approval stages.
    """
    from app.services.publishing_overview import PublishingOverviewService

    category_ids = scope.allowed_ids if scope.is_scoped else None
    data = PublishingOverviewService(service.db).overview(category_ids=category_ids)
    return PublishingOverviewRead(
        totals=data["totals"],
        telegram_by_status=data["telegram_by_status"],
        blog_by_status=data["blog_by_status"],
        channels=data.get("channels", {}),
        policies=list_policies(service, scope),
        telegram_jobs=[_job_read(job) for job in data["telegram_jobs"]],
        manual_jobs=[_job_read(job) for job in data.get("manual_jobs", [])],
        blog_articles=[_blog_article_read(article) for article in data["blog_articles"]],
    )


@router.get("/publishing/channels", response_model=list[ChannelCapabilityRead])
def list_channels(_service: ServiceDep) -> list[ChannelCapabilityRead]:
    """Capability matrix: which channels truly deliver and which are manual."""

    return [ChannelCapabilityRead(**item) for item in channel_capabilities()]


def _blog_article_read(article) -> BlogPublishingArticleRead:
    return BlogPublishingArticleRead(
        id=article.id,
        title=article.title,
        slug=article.slug,
        status=article.status,
        scheduled_at=article.scheduled_at,
        published_at=article.published_at,
        published_by=article.published_by,
        category_id=article.category_id,
        category_slug=article.category.slug if article.category else "",
        updated_at=article.updated_at,
    )


# ------------------------------------------------------------------ preview


@router.get("/publishing/items/candidates")
def list_candidates(
    service: ServiceDep,
    scope: ScopeDep,
    channel: str = Query(default="telegram"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict]:
    if channel not in ALL_CHANNELS:
        raise NotFoundError(f"Unknown channel: {channel}")
    items = service.candidates(
        category_ids=scope.allowed_ids if scope.is_scoped else None,
        channel=channel,
        limit=limit,
    )
    return [
        {
            "id": item.id,
            "title": item.title,
            "channel": item.channel,
            "topic_title": item.topic.title if item.topic else "",
            "category_id": item.topic.category_id if item.topic else None,
            "category_slug": item.topic.category.slug if item.topic and item.topic.category else "",
            "category_name": item.topic.category.name if item.topic and item.topic.category else "",
            "updated_at": item.updated_at,
        }
        for item in items
    ]


@router.get("/publishing/items/{item_id}/preview", response_model=PreviewRead)
def preview_item(item_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> PreviewRead:
    _assert_item_allowed(service, scope, item_id)
    data = service.preview(item_id)
    return PreviewRead(**data)


@router.post("/publishing/items/{item_id}/enqueue", response_model=JobRead, status_code=201)
def enqueue_item(
    item_id: uuid.UUID,
    payload: EnqueueRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> JobRead:
    _assert_item_allowed(service, scope, item_id)
    job = service.enqueue(item_id, actor=payload.actor, scheduled_at=payload.scheduled_at)
    service.db.refresh(job)
    return _job_read(service.get_job(job.id))


@router.post("/publishing/items/{item_id}/mark-published", response_model=JobRead)
def mark_item_published(
    item_id: uuid.UUID,
    payload: ManualPublishRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> JobRead:
    """Record a real human delivery for Instagram/YouTube.

    These channels have no send integration in this deployment, so the platform
    refuses to fake an automatic send. The editor who actually posted the item
    records the reference; the row is validated and idempotent.
    """

    if payload.channel not in MANUAL_CHANNELS:
        raise BusinessRuleError(
            "این کانال از مسیر انتشار خودکار استفاده می‌کند.",
            details={"channel": payload.channel},
        )
    _assert_item_allowed(service, scope, item_id)
    item = service.db.get(ContentItem, item_id)
    assert item is not None
    if item.channel != payload.channel:
        raise BusinessRuleError(
            "کانال انتخاب‌شده با کانال این محتوا مطابقت ندارد.",
            details={"item_channel": item.channel, "requested_channel": payload.channel},
        )
    job = ManualPublishingService(service.db).mark_published(
        item_id,
        channel=payload.channel,
        reference=payload.reference,
        actor=payload.actor,
        note=payload.note,
    )
    return _job_read(service.get_job(job.id))


# --------------------------------------------------------------------- jobs


@router.get("/publishing/jobs", response_model=JobList)
def list_jobs(
    service: ServiceDep,
    scope: ScopeDep,
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> JobList:
    if status is not None and status not in JOB_STATUSES:
        raise NotFoundError(f"Unknown job status: {status}")
    jobs, total = service.list_jobs(
        status=status,
        category_ids=scope.allowed_ids if scope.is_scoped else None,
        limit=limit,
        offset=offset,
    )
    return JobList(items=[_job_read(job) for job in jobs], total=total)


@router.get("/publishing/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> JobDetail:
    job = service.get_job(job_id)
    _assert_job_allowed(service, scope, job)
    return _job_detail(job)


@router.post("/publishing/jobs/{job_id}/cancel", response_model=JobRead)
def cancel_job(
    job_id: uuid.UUID,
    payload: CancelRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> JobRead:
    job = service.get_job(job_id)
    _assert_job_allowed(service, scope, job)
    return _job_read(service.cancel(job_id, actor=payload.actor, reason=payload.reason))


@router.post("/publishing/jobs/{job_id}/retry", response_model=JobRead)
def retry_job(
    job_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> JobRead:
    job = service.get_job(job_id)
    _assert_job_allowed(service, scope, job)
    return _job_read(service.retry(job_id, actor=payload.actor))


@router.post("/publishing/jobs/{job_id}/send-now", response_model=JobDetail)
def send_now(
    job_id: uuid.UUID,
    payload: ActorRequest,
    service: ServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> JobDetail:
    job = service.get_job(job_id)
    _assert_job_allowed(service, scope, job)
    service.send_now(job_id, actor=payload.actor)
    return _job_detail(service.get_job(job_id))


@router.post("/publishing/process-due")
def process_due(
    service: ServiceDep,
    _guard: Annotated[None, Depends(require_admin)] = None,
    limit: int = Query(default=5, ge=1, le=50),
) -> dict:
    """Publish every due job now (the worker calls the same service method)."""

    processed = service.process_due(limit=limit)
    return {"processed": processed, "count": len(processed)}


__all__ = ["router"]
