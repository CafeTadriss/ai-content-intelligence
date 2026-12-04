"""Unified topic decisions and per-topic channel selection.

The cycle workspace presents one topic card per candidate with three real
actions: approve (short channels), approve with long-form channels, or reject.
Those actions write the same ``topic_approvals`` rows the batch approval screen
uses, and additionally persist an explicit channel list on the topic.

Explicit channels are authoritative for :class:`ContentGenerationService`: a
topic whose human reviewer chose only Telegram never produces Blog, YouTube or
Reels items. Topics without an explicit list keep the legacy behaviour
(Telegram plus submitted Reels/Long-form selections), so existing cycles and
tests remain valid.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.models.content import ContentItem
from app.models.discovery import Topic
from app.models.editorial import TopicApproval
from app.models.enums import ApprovalDecision, ContentChannel, TopicStatus, WorkflowStatus, WorkflowType
from app.repositories.content import ContentRepository
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository, WorkflowRunRepository
from app.repositories.editorial import ContentSelectionRepository
from app.repositories.intelligence import AuditRepository
from app.repositories.research import ResearchRepository
from app.services.workflows import WorkflowService

CHANNEL_ORDER: tuple[str, ...] = (
    ContentChannel.TELEGRAM.value,
    ContentChannel.INSTAGRAM_REELS.value,
    ContentChannel.BLOG.value,
    ContentChannel.YOUTUBE.value,
)
CHANNEL_SET = set(CHANNEL_ORDER)

SHORT_APPROVAL_CHANNELS: tuple[str, ...] = (
    ContentChannel.TELEGRAM.value,
    ContentChannel.INSTAGRAM_REELS.value,
)
LONG_FORM_APPROVAL_CHANNELS: tuple[str, ...] = CHANNEL_ORDER

APPROVABLE_STATUSES = {
    TopicStatus.SCORED.value,
    TopicStatus.PENDING_APPROVAL.value,
    TopicStatus.NEEDS_REVIEW.value,
    TopicStatus.APPROVED.value,
    TopicStatus.REJECTED.value,
}


def normalize_channels(channels: list[str] | None) -> list[str] | None:
    """Validate and canonicalise a channel list, preserving the UI order."""

    if channels is None:
        return None
    normalized = [str(value).strip() for value in channels if str(value).strip()]
    unknown = sorted(set(normalized) - CHANNEL_SET)
    if unknown:
        raise BusinessRuleError(
            "کانال انتخاب‌شده معتبر نیست.",
            details={"unknown_channels": unknown, "allowed_channels": list(CHANNEL_ORDER)},
        )
    if not normalized:
        raise BusinessRuleError("حداقل یک کانال انتشار باید انتخاب شود.")
    wanted = set(normalized)
    return [channel for channel in CHANNEL_ORDER if channel in wanted]


@dataclass
class TopicDecisionResult:
    topic_id: uuid.UUID
    status: str
    decision: str
    selected_channels: list[str]
    research_workflow_id: uuid.UUID | None = None
    generation_workflow_id: uuid.UUID | None = None
    generation_started: bool = False
    research_started: bool = False
    note: str | None = None


class TopicChannelService:
    """Channel selection plus the three quick decisions for one topic."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)
        self.selections = ContentSelectionRepository(db)
        self.content = ContentRepository(db)
        self.research = ResearchRepository(db)
        self.workflows = WorkflowRunRepository(db)
        self.audit = AuditRepository(db)

    # -------------------------------------------------------------- internals

    def _topic(self, cycle_id: uuid.UUID, topic_id: uuid.UUID) -> Topic:
        if self.cycles.get(cycle_id) is None:
            raise NotFoundError("Discovery cycle not found")
        topic = self.topics.get(topic_id)
        if topic is None or topic.discovery_cycle_id != cycle_id:
            raise NotFoundError("Topic not found in this cycle")
        return topic

    def _active_generation(self, cycle_id: uuid.UUID):
        latest = self.workflows.latest_for(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            cycle_id=cycle_id,
        )
        if latest is not None and latest.status in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
        ):
            return latest
        return None

    def _topic_has_items(self, topic_id: uuid.UUID) -> bool:
        count = self.db.scalar(
            select(func.count())
            .select_from(ContentItem)
            .where(ContentItem.topic_id == topic_id)
        )
        return bool(count)

    # --------------------------------------------------------------- public

    def set_channels(
        self,
        cycle_id: uuid.UUID,
        topic_id: uuid.UUID,
        channels: list[str],
        *,
        actor: str,
    ) -> Topic:
        """Persist the human channel choice for one topic.

        Saving is refused while generation is active because the persisted plan
        snapshot would no longer describe the running work.
        """

        topic = self._topic(cycle_id, topic_id)
        if topic.status == TopicStatus.REJECTED.value:
            raise BusinessRuleError("موضوع ردشده را نمی‌توان برای تولید انتخاب کرد؛ ابتدا آن را تأیید کنید.")
        active = self._active_generation(cycle_id)
        if active is not None:
            raise ConflictError(
                "تولید محتوا در حال اجراست؛ تغییر کانال‌ها تا پایان اجرا ممکن نیست.",
                details={"workflow_id": str(active.id)},
            )

        normalized = normalize_channels(channels)
        assert normalized is not None
        topic.selected_channels = normalized
        self.audit.add(
            event_type="topic_channels_selected",
            entity_type="topic",
            entity_id=topic.id,
            actor=actor,
            details={"channels": normalized, "cycle_id": str(cycle_id)},
        )
        self.db.commit()
        return topic

    def quick_decision(
        self,
        cycle_id: uuid.UUID,
        topic_id: uuid.UUID,
        *,
        decision: str,
        channels: list[str] | None,
        actor: str,
        review_note: str | None = None,
    ) -> TopicDecisionResult:
        """Apply approve / approve-long-form / reject and start real work.

        The decision is written once and is idempotent: re-running the same
        action updates the existing approval row instead of creating a second
        one, and generation is only enqueued when no run is active.
        """

        if decision not in {"approve", "approve_long_form", "reject"}:
            raise BusinessRuleError("تصمیم موضوع معتبر نیست.")

        topic = self._topic(cycle_id, topic_id)
        if decision != "reject" and topic.status not in APPROVABLE_STATUSES:
            raise BusinessRuleError(
                "این موضوع هنوز امتیازدهی نشده و قابل تأیید نیست.",
                details={"status": topic.status},
            )

        if decision == "reject":
            selected = self.normalize_rejection(topic, actor)
            approval_decision = ApprovalDecision.REJECTED
            topic.status = TopicStatus.REJECTED.value
        else:
            default_channels = (
                LONG_FORM_APPROVAL_CHANNELS if decision == "approve_long_form" else SHORT_APPROVAL_CHANNELS
            )
            selected = normalize_channels(channels) if channels is not None else list(default_channels)
            assert selected is not None
            if not selected:
                raise BusinessRuleError("حداقل یک کانال انتشار باید انتخاب شود.")
            approval_decision = ApprovalDecision.APPROVED
            topic.status = TopicStatus.APPROVED.value
            topic.selected_channels = selected

        approval = self.db.query(TopicApproval).filter(TopicApproval.topic_id == topic.id).one_or_none()
        if approval is None:
            approval = TopicApproval(topic_id=topic.id)
            self.db.add(approval)
        approval.decision = approval_decision.value
        approval.reviewer_id = actor
        approval.review_note = review_note
        approval.reviewed_at = datetime.now(UTC)
        self.audit.add(
            event_type=f"topic_{decision}",
            entity_type="topic",
            entity_id=topic.id,
            actor=actor,
            details={
                "cycle_id": str(cycle_id),
                "decision": decision,
                "channels": selected,
                "review_note": review_note,
            },
        )
        self.db.commit()

        result = TopicDecisionResult(
            topic_id=topic.id,
            status=topic.status,
            decision=decision,
            selected_channels=selected,
        )
        if decision == "reject":
            return result

        # Fast path: briefs already exist, so content generation can start now.
        if self._all_approved_topics_have_briefs(cycle_id):
            workflow = self._enqueue_generation(cycle_id)
            if workflow is not None:
                result.generation_workflow_id = workflow.id
                result.generation_started = True
            return result

        # Slow path: research is the prerequisite. Queue it once; the research
        # executor auto-advances to generation when the last brief exists.
        research = self._enqueue_research(cycle_id)
        if research is not None:
            result.research_workflow_id = research.id
            result.research_started = True
            result.note = "پژوهش موضوع آغاز شد و پس از تکمیل، تولید محتوا خودکار شروع می‌شود."
        else:
            result.note = "پژوهش این چرخه در حال اجراست؛ تولید محتوا پس از تکمیل آن آغاز می‌شود."
        return result

    def normalize_rejection(self, topic: Topic, actor: str) -> list[str]:
        """Reject only when no generated content depends on the topic."""

        if self._topic_has_items(topic.id):
            raise BusinessRuleError(
                "برای این موضوع محتوا تولید شده است و رد آن مجاز نیست.",
                details={"topic_id": str(topic.id)},
            )
        submitted = [
            row
            for row in self.selections.list_for_topics([topic.id])
            if row.is_submitted
        ]
        if submitted:
            raise BusinessRuleError(
                "این موضوع در انتخاب‌های ارسال‌شده استفاده شده است؛ ابتدا انتخاب‌ها را به‌روزرسانی کنید."
            )
        topic.selected_channels = []
        return []

    def _all_approved_topics_have_briefs(self, cycle_id: uuid.UUID) -> bool:
        approved = self.topics.list_approved(cycle_id)
        if not approved:
            return False
        return all(self.research.latest_brief_for_topic(topic.id) is not None for topic in approved)

    def _enqueue_generation(self, cycle_id: uuid.UUID):
        if self._active_generation(cycle_id) is not None:
            return None
        service = WorkflowService(self.db)
        return service.enqueue_content_generation(cycle_id)

    def _enqueue_research(self, cycle_id: uuid.UUID):
        latest = self.workflows.latest_for(
            workflow_type=WorkflowType.RESEARCH.value,
            cycle_id=cycle_id,
        )
        if latest is not None and latest.status in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
        ):
            return None
        service = WorkflowService(self.db)
        return service.enqueue_research(cycle_id)


__all__ = [
    "CHANNEL_ORDER",
    "LONG_FORM_APPROVAL_CHANNELS",
    "SHORT_APPROVAL_CHANNELS",
    "TopicChannelService",
    "TopicDecisionResult",
    "normalize_channels",
]
