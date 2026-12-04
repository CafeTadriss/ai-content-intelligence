"""Topic approval endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.api.deps import (
    CategoryScope,
    assert_topic_ids_allowed,
    get_category_scope,
    get_db,
    require_reviewer,
)
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.models.enums import WorkflowType
from app.schemas.approvals import (
    ApprovalStatusRead,
    ApprovalSubmitRead,
    ApprovalSubmitRequest,
    ApprovalValidationRead,
    TopicChannelsRead,
    TopicChannelsUpdate,
    TopicDecisionRead,
    TopicDecisionRequest,
)
from app.services.approvals import ApprovalService
from app.services.dispatch import dispatch_workflow
from app.services.notifications import NotificationService, emit_safely
from app.services.topic_channels import TopicChannelService
from app.services.workflows import WorkflowService

router = APIRouter(tags=["approvals"])


def _service(db: Annotated[Session, Depends(get_db)]) -> ApprovalService:
    return ApprovalService(db)


ServiceDep = Annotated[ApprovalService, Depends(_service)]

ScopeDep = Annotated[CategoryScope, Depends(get_category_scope)]


def _workflow_service(db: Annotated[Session, Depends(get_db)]) -> WorkflowService:
    return WorkflowService(db)


WorkflowServiceDep = Annotated[WorkflowService, Depends(_workflow_service)]


def _topic_channels_service(db: Annotated[Session, Depends(get_db)]) -> TopicChannelService:
    return TopicChannelService(db)


TopicChannelsServiceDep = Annotated[TopicChannelService, Depends(_topic_channels_service)]


def _scoped_topic(service: TopicChannelService, cycle_id: uuid.UUID, topic_id: uuid.UUID, scope: CategoryScope):
    topic = service.topics.get(topic_id)
    if topic is None or topic.discovery_cycle_id != cycle_id:
        raise NotFoundError("Topic not found in this cycle")
    scope.assert_allowed(topic.category_id)
    return topic


@router.get("/cycles/{cycle_id}/approvals", response_model=ApprovalStatusRead)
def get_approval_status(cycle_id: uuid.UUID, service: ServiceDep, scope: ScopeDep) -> ApprovalStatusRead:
    return service.status(cycle_id, category_ids=scope.allowed_ids if scope.is_scoped else None)


@router.post("/cycles/{cycle_id}/approvals/validate", response_model=ApprovalValidationRead)
def validate_approvals(
    cycle_id: uuid.UUID,
    payload: ApprovalSubmitRequest,
    service: ServiceDep,
    scope: Annotated[CategoryScope, Depends(get_category_scope)],
) -> ApprovalValidationRead:
    assert_topic_ids_allowed(scope, service.db, (decision.topic_id for decision in payload.decisions))
    return service.validate(cycle_id, payload).as_read()


@router.post("/cycles/{cycle_id}/approvals", response_model=ApprovalSubmitRead)
def submit_approvals(
    cycle_id: uuid.UUID,
    payload: ApprovalSubmitRequest,
    service: ServiceDep,
    workflows: WorkflowServiceDep,
    background_tasks: BackgroundTasks,
    scope: Annotated[CategoryScope, Depends(get_category_scope)],
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> ApprovalSubmitRead:
    # Managers may only approve topics inside their own categories.
    assert_topic_ids_allowed(scope, service.db, (decision.topic_id for decision in payload.decisions))
    status = service.submit(cycle_id, payload)
    research_workflow_id: uuid.UUID | None = None
    advanced = False
    if status.is_complete:
        # Approval is the only automatic hand-off: once the configured counts
        # are exact, research starts without an extra click. Existing or
        # finished research is not restarted.
        try:
            research = workflows.auto_advance_after_approval(cycle_id)
        except (BusinessRuleError, ConflictError):
            research = None
        if research is not None:
            dispatch_workflow(background_tasks, research.id, WorkflowType.RESEARCH.value)
            research_workflow_id = research.id
            advanced = True
        cycle = service.cycles.get(cycle_id)
        if cycle is not None:
            category_id = cycle.workspace_category_id
            emit_safely(
                lambda: NotificationService(service.db).notify_roles(
                    ["editor", "reviewer"],
                    kind="approval.completed",
                    title="تأیید موضوعات کامل شد",
                    body=(
                        f"چرخه «{cycle.name or 'بدون نام'}» به هدف تأیید رسید و مرحله پژوهش "
                        f"{'به‌صورت خودکار آغاز شد.' if advanced else 'آماده اجراست.'}"
                    ),
                    link=f"/cycles/{cycle_id}/research",
                    category_id=category_id,
                    cycle_id=cycle_id,
                    dedupe_key=f"approval-completed:{cycle_id}",
                )
            )
    return ApprovalSubmitRead(
        **status.model_dump(),
        research_workflow_id=research_workflow_id,
        advanced=advanced,
    )


@router.patch(
    "/cycles/{cycle_id}/topics/{topic_id}/channels",
    response_model=TopicChannelsRead,
)
def update_topic_channels(
    cycle_id: uuid.UUID,
    topic_id: uuid.UUID,
    payload: TopicChannelsUpdate,
    service: TopicChannelsServiceDep,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> TopicChannelsRead:
    """Persist the human channel choice that drives content generation."""

    _scoped_topic(service, cycle_id, topic_id, scope)
    topic = service.set_channels(cycle_id, topic_id, payload.channels, actor=payload.actor)
    return TopicChannelsRead(topic_id=topic.id, selected_channels=topic.selected_channels or [])


@router.post(
    "/cycles/{cycle_id}/topics/{topic_id}/decision",
    response_model=TopicDecisionRead,
)
def decide_topic(
    cycle_id: uuid.UUID,
    topic_id: uuid.UUID,
    payload: TopicDecisionRequest,
    service: TopicChannelsServiceDep,
    background_tasks: BackgroundTasks,
    scope: ScopeDep,
    _guard: Annotated[None, Depends(require_reviewer)] = None,
) -> TopicDecisionRead:
    """Quick approve / approve-with-long-form / reject with real side effects."""

    topic = _scoped_topic(service, cycle_id, topic_id, scope)
    result = service.quick_decision(
        cycle_id,
        topic_id,
        decision=payload.decision,
        channels=payload.channels,
        actor=payload.reviewer_id,
        review_note=payload.review_note,
    )
    if result.research_workflow_id is not None:
        dispatch_workflow(background_tasks, result.research_workflow_id, WorkflowType.RESEARCH.value)
    if result.generation_workflow_id is not None:
        dispatch_workflow(
            background_tasks,
            result.generation_workflow_id,
            WorkflowType.CONTENT_GENERATION.value,
        )

    labels = {
        "approve": "تأیید کوتاه",
        "approve_long_form": "تأیید با نسخه بلند",
        "reject": "رد موضوع",
    }
    stamp = topic.updated_at.isoformat() if topic.updated_at else ""
    emit_safely(
        lambda: NotificationService(service.db).notify_roles(
            ["editor", "reviewer"],
            kind=f"topic.decision.{payload.decision}",
            title=f"تصمیم موضوع: {labels[payload.decision]}",
            body=f"«{topic.title}» با کانال‌های {', '.join(result.selected_channels) or '—'} ثبت شد.",
            link=f"/cycles/{cycle_id}/topics/{topic_id}",
            category_id=topic.category_id,
            cycle_id=cycle_id,
            dedupe_key=f"topic-decision:{topic_id}:{payload.decision}:{stamp}",
        )
    )
    return TopicDecisionRead(
        topic_id=result.topic_id,
        status=result.status,
        decision=result.decision,
        selected_channels=result.selected_channels,
        research_workflow_id=result.research_workflow_id,
        generation_workflow_id=result.generation_workflow_id,
        generation_started=result.generation_started,
        research_started=result.research_started,
        note=result.note,
    )
