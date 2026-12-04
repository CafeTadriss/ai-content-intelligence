"""Content generation, review, QC and export endpoints."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    CategoryScope,
    assert_topic_allowed,
    get_category_scope,
    get_db,
    require_editor,
    require_reviewer,
)
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.content import ContentItem, ContentPackage, QualityCheck
from app.models.enums import ContentChannel, ContentItemStatus, ContentReviewDecision, WorkflowType
from app.repositories.content import ContentRepository
from app.repositories.discovery import DiscoveryCycleRepository
from app.repositories.intelligence import ContentPlanRepository
from app.schemas.content import (
    ChannelProgressRead,
    ContentEditRequest,
    ContentItemPage,
    ContentItemRead,
    ContentPackageRead,
    ContentPlanRead,
    ContentProgressRead,
    ContentReviewRequest,
    ContentRevisionListRead,
    ContentRevisionRead,
    ContentRevisionRequest,
    DashboardRead,
    PublicationConfirmRequest,
    QualityCheckRead,
    QualitySummaryRead,
)
from app.schemas.workflows import WorkflowRead, WorkflowStartResponse
from app.services.content import ContentGenerationService, refresh_package_statuses
from app.services.dashboard import DashboardService
from app.services.dispatch import dispatch_workflow
from app.services.notifications import NotificationService, emit_safely
from app.services.quality import QualityControlService
from app.services.workflows import WorkflowService

router = APIRouter(tags=["content"])

logger = logging.getLogger(__name__)


def _content_repo(db: Annotated[Session, Depends(get_db)]) -> ContentRepository:
    return ContentRepository(db)


ContentRepoDep = Annotated[ContentRepository, Depends(_content_repo)]


def _workflow_service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


WorkflowServiceDep = Annotated[WorkflowService, Depends(_workflow_service)]


def _quality_service(db: Annotated[Session, Depends(get_db)]) -> QualityControlService:
    return QualityControlService(db)


QualityServiceDep = Annotated[QualityControlService, Depends(_quality_service)]


def _dashboard_service(db: Annotated[Session, Depends(get_db)]) -> DashboardService:
    return DashboardService(db)


DashboardServiceDep = Annotated[DashboardService, Depends(_dashboard_service)]
ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _quality_read(check: QualityCheck) -> QualityCheckRead:
    return QualityCheckRead(
        id=check.id,
        content_item_id=check.content_item_id,
        status=check.status,
        checks=check.checks or [],
        explanation=check.explanation,
        suggested_corrections=check.suggested_corrections or [],
        created_at=check.created_at,
    )


def _latest_quality(item: ContentItem) -> QualityCheck | None:
    if not item.quality_checks:
        return None
    return max(item.quality_checks, key=lambda check: check.created_at)


def _item_read(item: ContentItem) -> ContentItemRead:
    topic = item.topic
    latest = _latest_quality(item)
    return ContentItemRead(
        id=item.id,
        content_package_id=item.content_package_id,
        discovery_cycle_id=item.discovery_cycle_id,
        topic_id=item.topic_id,
        topic_title=topic.title if topic else "",
        category_slug=topic.category.slug if topic and topic.category else "",
        category_name=topic.category.name if topic and topic.category else "",
        channel=item.channel,
        status=item.status,
        title=item.title,
        body=item.body,
        structured_output=item.structured_output or {},
        prompt_name=item.prompt_name,
        prompt_version=item.prompt_version,
        generation_model=item.generation_model,
        generation_provider=item.generation_provider,
        token_usage=item.token_usage or {},
        content_hash=item.content_hash,
        research_brief_id=item.research_brief_id,
        research_brief_version=item.research_brief_version,
        reviewed_by=item.reviewed_by,
        review_note=item.review_note,
        reviewed_at=item.reviewed_at,
        error_message=item.error_message,
        revision_count=item.revision_count or 0,
        publication_status=item.publication_status or "unpublished",
        published_at=item.published_at,
        publication_reference=item.publication_reference,
        latest_quality=_quality_read(latest) if latest else None,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _package_read(package: ContentPackage) -> ContentPackageRead:
    topic = package.topic
    brief_version = package.research_brief.version if package.research_brief else None
    return ContentPackageRead(
        id=package.id,
        topic_id=package.topic_id,
        topic_title=topic.title if topic else "",
        category_slug=topic.category.slug if topic and topic.category else "",
        category_name=topic.category.name if topic and topic.category else "",
        research_brief_id=package.research_brief_id,
        research_brief_version=brief_version,
        status=package.status,
        channels=[item.channel for item in sorted(package.items, key=lambda item: item.channel)],
        item_statuses={item.channel: item.status for item in package.items},
        created_at=package.created_at,
        updated_at=package.updated_at,
    )


@router.get("/cycles/{cycle_id}/plan", response_model=ContentPlanRead)
def get_cycle_plan(cycle_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> ContentPlanRead:
    """Return the persisted generation plan, building it on first request.

    Building the plan only reads persisted approval/selection/brief state; no
    LLM call is involved, so the mock provider is safe here.
    """

    from app.providers.llm.mock import MockLLMProvider
    from app.services.content import ContentGenerationService

    plan = ContentPlanRepository(db).get_for_cycle(cycle_id)
    if plan is None:
        planner = ContentGenerationService(db, llm_provider=MockLLMProvider())
        tasks = planner.build_plan(cycle_id)
        snapshot = planner.persist_plan(cycle_id, tasks, created_by="preview")
        db.commit()
        return ContentPlanRead(
            cycle_id=cycle_id,
            total_tasks=snapshot["total_tasks"],
            expected_counts=snapshot["expected_counts"],
            tasks=snapshot["tasks"],
            created_by="preview",
            created_at=None,
        )
    return ContentPlanRead(
        cycle_id=cycle_id,
        total_tasks=plan.plan.get("total_tasks", len(plan.plan.get("tasks", []))),
        expected_counts=plan.plan.get("expected_counts", {}),
        tasks=plan.plan.get("tasks", []),
        created_by=plan.created_by,
        created_at=plan.created_at,
    )


@router.post(
    "/cycles/{cycle_id}/content/start",
    response_model=WorkflowStartResponse,
    status_code=202,
)
def start_content_generation(
    cycle_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    service: WorkflowServiceDep,
    force: bool = Query(default=False),
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> WorkflowStartResponse:
    workflow = service.enqueue_content_generation(cycle_id, force=force)
    dispatch_workflow(background_tasks, workflow.id, WorkflowType.CONTENT_GENERATION.value)
    return WorkflowStartResponse(workflow_id=workflow.id, status=workflow.status)


@router.get("/cycles/{cycle_id}/content", response_model=ContentProgressRead)
def get_content_progress(
    cycle_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
) -> ContentProgressRead:
    from app.providers.llm.mock import MockLLMProvider

    progress = ContentGenerationService(db, llm_provider=MockLLMProvider()).progress(cycle_id)
    workflow = progress.get("workflow")
    by_channel = {
        channel: ChannelProgressRead(
            expected=progress["expected_by_channel"].get(channel, 0),
            total=bucket["total"],
            ready=bucket.get("ready", 0),
            by_status=bucket["by_status"],
        )
        for channel, bucket in progress["by_channel"].items()
    }
    return ContentProgressRead(
        cycle_id=cycle_id,
        expected_total=progress["expected_total"],
        generated_total=progress["generated_total"],
        ready_total=progress["ready_total"],
        failed_total=progress["failed_total"],
        expected_by_channel=progress["expected_by_channel"],
        totals=progress["totals"],
        by_channel=by_channel,
        is_complete=progress["is_complete"],
        workflow=WorkflowRead.model_validate(workflow) if workflow else None,
    )


@router.get("/cycles/{cycle_id}/content/packages", response_model=list[ContentPackageRead])
def list_content_packages(cycle_id: uuid.UUID, repo: ContentRepoDep, scope: ScopeDep) -> list[ContentPackageRead]:
    if DiscoveryCycleRepository(repo.db).get(cycle_id) is None:
        raise NotFoundError("Discovery cycle not found")
    packages = repo.list_packages(cycle_id, category_ids=scope.allowed_ids if scope.is_scoped else None)
    return [_package_read(package) for package in packages]


@router.get("/cycles/{cycle_id}/content/items", response_model=ContentItemPage)
def list_content_items(
    cycle_id: uuid.UUID,
    repo: ContentRepoDep,
    scope: ScopeDep,
    channel: ContentChannel | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    topic_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> ContentItemPage:
    if DiscoveryCycleRepository(repo.db).get(cycle_id) is None:
        raise NotFoundError("Discovery cycle not found")
    items, total = repo.list_items(
        cycle_id=cycle_id,
        channel=channel.value if channel else None,
        category_slug=category,
        category_ids=scope.allowed_ids if scope.is_scoped else None,
        status=status,
        topic_id=topic_id,
        limit=limit,
        offset=offset,
    )
    return ContentItemPage(
        items=[_item_read(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/content/items/{item_id}", response_model=ContentItemRead)
def get_content_item(item_id: uuid.UUID, repo: ContentRepoDep, scope: ScopeDep) -> ContentItemRead:
    item = repo.get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, repo.db, item.topic_id)
    return _item_read(item)


@router.patch("/content/items/{item_id}", response_model=ContentItemRead)
def edit_content_item(
    item_id: uuid.UUID,
    payload: ContentEditRequest,
    repo: ContentRepoDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> ContentItemRead:
    item = repo.get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, repo.db, item.topic_id)
    if item.status == ContentItemStatus.APPROVED.value:
        raise BusinessRuleError("Approved content cannot be edited; start a new review cycle first.")
    if payload.title is None and payload.body is None:
        raise BusinessRuleError("Provide a title, a body, or both.")
    if payload.title is not None:
        item.title = payload.title.strip()
    if payload.body is not None:
        item.body = payload.body
    item.content_hash = hashlib.sha256(f"{item.title or ''}\n{item.body}".encode()).hexdigest()
    item.status = ContentItemStatus.GENERATED.value
    item.error_message = None
    repo.db.commit()
    refresh_package_statuses(repo.db, item.discovery_cycle_id)
    repo.db.commit()
    item = repo.get_item(item_id)
    return _item_read(item)  # type: ignore[arg-type]


@router.post("/content/items/{item_id}/revisions", response_model=ContentItemRead, status_code=202)
def request_content_revision(
    item_id: uuid.UUID,
    payload: ContentRevisionRequest,
    db: Annotated[Session, Depends(get_db)],
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> ContentItemRead:
    """Snapshot the current version and regenerate once with the feedback.

    Bounded by ``CONTENT_MAX_REVISIONS``; after the bound, manual editing is
    the only path forward.
    """

    from app.repositories.content import ContentRepository
    from app.services.revision import RevisionService

    item = ContentRepository(db).get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, db, item.topic_id)
    item = RevisionService(db).request_revision(
        item_id,
        feedback=payload.feedback,
        actor=payload.reviewer_id,
    )
    return _item_read(item)


@router.get("/content/items/{item_id}/revisions", response_model=ContentRevisionListRead)
def list_content_revisions(
    item_id: uuid.UUID,
    repo: ContentRepoDep,
) -> ContentRevisionListRead:
    from app.services.revision import RevisionService

    if repo.get_item(item_id) is None:
        raise NotFoundError("Content item not found")
    revisions = RevisionService(repo.db).list_revisions(item_id)
    return ContentRevisionListRead(
        item_id=item_id,
        revisions=[
            ContentRevisionRead(
                id=revision.id,
                version=revision.version,
                title=revision.title,
                quality_status=revision.quality_status,
                feedback=revision.feedback,
                model=revision.model,
                created_at=revision.created_at,
            )
            for revision in revisions
        ],
    )


@router.post("/content/items/{item_id}/review", response_model=ContentItemRead)
def review_content_item(
    item_id: uuid.UUID,
    payload: ContentReviewRequest,
    repo: ContentRepoDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> ContentItemRead:
    item = repo.get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, repo.db, item.topic_id)
    allowed_statuses = {
        ContentItemStatus.REVIEW.value,
        ContentItemStatus.GENERATED.value,
        ContentItemStatus.FAILED.value,
    }
    if item.status in {ContentItemStatus.APPROVED.value, ContentItemStatus.REJECTED.value}:
        raise BusinessRuleError("This content item already has a final human decision.")
    if item.status not in allowed_statuses:
        raise BusinessRuleError(
            "Only generated, checked or failed content can be reviewed.",
            details={"status": item.status},
        )

    if payload.decision == ContentReviewDecision.APPROVED:
        # Duplicate rules are enforced at the publishing boundary; the approved
        # content is then stored in the vector archive for future checks.
        from app.services.publishing import PublishingService

        PublishingService(repo.db).publish(item, distinctness_note=payload.distinctness_note)
        item.status = ContentItemStatus.APPROVED.value
        # Approval only makes the item export-ready; external publication is a
        # separate, explicit human confirmation (POST /content/items/{id}/publish).
        if (item.publication_status or "unpublished") == "unpublished":
            item.publication_status = "export_ready"
    elif payload.decision == ContentReviewDecision.REJECTED:
        item.status = ContentItemStatus.REJECTED.value
    else:
        item.status = ContentItemStatus.REVIEW.value
    item.reviewed_by = payload.reviewer_id
    item.review_note = payload.review_note
    item.reviewed_at = datetime.now(UTC)
    repo.db.commit()
    refresh_package_statuses(repo.db, item.discovery_cycle_id)
    repo.db.commit()
    if payload.decision == ContentReviewDecision.APPROVED:
        # Phase 6: a category policy may opt into automatic Telegram publishing.
        # Queueing happens only after the human approval is committed, and a
        # failure here must never undo or fail the approval itself.
        from app.services.telegram_publishing import TelegramPublishingService

        try:
            TelegramPublishingService(repo.db).auto_enqueue(
                item_id, actor=payload.reviewer_id or "system"
            )
        except Exception:
            repo.db.rollback()
            logger.exception(
                "telegram_auto_enqueue_failed",
                extra={"extra_fields": {"content_item_id": str(item_id)}},
            )

    category_id = item.topic.category_id if item.topic else None
    if payload.decision == ContentReviewDecision.CHANGES_REQUESTED:
        emit_safely(
            lambda: NotificationService(repo.db).notify_roles(
                ["editor", "reviewer"],
                kind="content.changes_requested",
                title="درخواست اصلاح محتوا",
                body=f"«{item.title or item.topic.title}» نیازمند اصلاح است: {(payload.review_note or '')[:200]}",
                link=f"/cycles/{item.discovery_cycle_id}/content/{item.id}",
                category_id=category_id,
                cycle_id=item.discovery_cycle_id,
                dedupe_key=f"content-changes:{item.id}:{item.updated_at.isoformat() if item.updated_at else ''}",
            )
        )
    elif payload.decision == ContentReviewDecision.REJECTED:
        emit_safely(
            lambda: NotificationService(repo.db).notify_roles(
                ["editor", "reviewer"],
                kind="content.rejected",
                title="محتوا رد شد",
                body=f"«{item.title or item.topic.title}» در بازبینی رد شد.",
                link=f"/cycles/{item.discovery_cycle_id}/content/{item.id}",
                category_id=category_id,
                cycle_id=item.discovery_cycle_id,
                dedupe_key=f"content-rejected:{item.id}",
            )
        )
    item = repo.get_item(item_id)
    return _item_read(item)  # type: ignore[arg-type]


@router.post("/content/items/{item_id}/publish", response_model=ContentItemRead)
def confirm_publication(
    item_id: uuid.UUID,
    payload: PublicationConfirmRequest,
    repo: ContentRepoDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> ContentItemRead:
    """Explicit external-publication confirmation.

    Approval alone never marks content published: this endpoint is the only
    place ``publication_status`` becomes ``published``. Re-confirming the same
    item is idempotent.
    """

    from app.repositories.intelligence import AuditRepository

    item = repo.get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, repo.db, item.topic_id)
    if item.status != ContentItemStatus.APPROVED.value:
        raise BusinessRuleError(
            "Only approved content can be confirmed as published.",
            details={"status": item.status},
        )
    if item.publication_status == "published" and item.publication_reference == payload.reference:
        return _item_read(item)

    item.publication_status = "published"
    item.published_at = datetime.now(UTC)
    item.publication_reference = (payload.reference or f"manual:{item.id}")[:500]
    AuditRepository(repo.db).add(
        event_type="publication_confirmed",
        entity_type="content_item",
        entity_id=item.id,
        actor=payload.actor or payload.reviewer_id,
        details={"reference": item.publication_reference},
    )
    repo.db.commit()
    item = repo.get_item(item_id)
    return _item_read(item)  # type: ignore[arg-type]


@router.post("/content/items/{item_id}/quality-check", response_model=QualityCheckRead)
def check_content_item(item_id: uuid.UUID, service: QualityServiceDep, scope: ScopeDep) -> QualityCheckRead:
    from app.repositories.content import ContentRepository

    item = ContentRepository(service.db).get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, service.db, item.topic_id)
    return _quality_read(service.run_item(item_id))


@router.get("/content/items/{item_id}/quality-checks", response_model=list[QualityCheckRead])
def list_item_quality_checks(item_id: uuid.UUID, repo: ContentRepoDep, scope: ScopeDep) -> list[QualityCheckRead]:
    item = repo.get_item(item_id)
    if item is None:
        raise NotFoundError("Content item not found")
    assert_topic_allowed(scope, repo.db, item.topic_id)
    return [_quality_read(check) for check in repo.list_quality_checks(item_id)]


@router.post(
    "/cycles/{cycle_id}/quality/start",
    response_model=WorkflowStartResponse,
    status_code=202,
)
def start_quality_check(
    cycle_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    service: WorkflowServiceDep,
    force: bool = Query(default=False),
    _guard: Annotated[None, Depends(require_editor)] = None,
) -> WorkflowStartResponse:
    workflow = service.enqueue_quality_check(cycle_id, force=force)
    dispatch_workflow(background_tasks, workflow.id, WorkflowType.QUALITY_CHECK.value)
    return WorkflowStartResponse(workflow_id=workflow.id, status=workflow.status)


@router.get("/cycles/{cycle_id}/quality", response_model=QualitySummaryRead)
def get_quality_summary(cycle_id: uuid.UUID, service: QualityServiceDep) -> QualitySummaryRead:
    return QualitySummaryRead(**service.summary(cycle_id))


@router.get("/cycles/{cycle_id}/dashboard", response_model=DashboardRead)
def get_cycle_dashboard(cycle_id: uuid.UUID, service: DashboardServiceDep) -> DashboardRead:
    return service.get(cycle_id)


@router.get("/cycles/{cycle_id}/export")
def export_content(
    cycle_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    scope: ScopeDep,
    format: Literal["json", "markdown", "csv"] = Query(default="json"),
    channel: ContentChannel | None = Query(default=None),
    status: str = Query(default="approved", description="Comma-separated statuses, or 'all'."),
) -> Response:
    from app.providers.llm.mock import MockLLMProvider

    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    statuses = None if status == "all" else [value.strip() for value in status.split(",") if value.strip()]
    items = service.export_items(
        cycle_id,
        channel=channel.value if channel else None,
        statuses=statuses,
    )
    if scope.is_scoped:
        # Exports only ever contain content of the caller's categories.
        allowed = set(scope.allowed_ids or [])
        items = [item for item in items if item.topic and item.topic.category_id in allowed]
    payload = [
        {
            "id": str(item.id),
            "topic": item.topic.title if item.topic else "",
            "category": item.topic.category.slug if item.topic and item.topic.category else "",
            "channel": item.channel,
            "status": item.status,
            "title": item.title or "",
            "body": item.body,
            "sources": (item.research_brief.sources if item.research_brief else []),
            "prompt_name": item.prompt_name,
            "prompt_version": item.prompt_version,
            "model": item.generation_model,
            "provider": item.generation_provider,
        }
        for item in items
    ]
    filename = f"cafetadris-cycle-{cycle_id}-{format}"
    if format == "json":
        return Response(
            content=json.dumps(payload, ensure_ascii=False, indent=2),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}.json"'},
        )
    if format == "markdown":
        blocks = []
        for entry in payload:
            blocks.append(
                f"# {entry['title']}\n\n"
                f"- Topic: {entry['topic']}\n"
                f"- Category: {entry['category']}\n"
                f"- Channel: {entry['channel']}\n"
                f"- Status: {entry['status']}\n\n"
                f"{entry['body']}\n"
            )
        return Response(
            content="\n---\n\n".join(blocks),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}.md"'},
        )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "topic", "category", "channel", "status", "title", "body", "sources"])
    for entry in payload:
        sources = " ".join(str(source.get("url", "")) for source in entry["sources"])
        writer.writerow(
            [
                entry["id"],
                entry["topic"],
                entry["category"],
                entry["channel"],
                entry["status"],
                entry["title"],
                entry["body"],
                sources,
            ]
        )
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )


__all__ = ["router"]
