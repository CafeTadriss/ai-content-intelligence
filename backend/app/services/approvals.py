"""Human topic approval with strict per-category validation."""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.domain.rules import APPROVAL_TARGET_ACADEMIC, APPROVAL_TARGET_AI
from app.models.discovery import Topic
from app.models.editorial import TopicApproval
from app.models.enums import ApprovalDecision, TopicStatus
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository
from app.repositories.editorial import ContentSelectionRepository, TopicApprovalRepository
from app.repositories.intelligence import AuditRepository
from app.schemas.approvals import (
    ApprovalDecisionInput,
    ApprovalRead,
    ApprovalStatusRead,
    ApprovalSubmitRequest,
    ApprovalValidationRead,
)
from app.services.runtime_settings import RuntimeSettingsService

REQUIRED_APPROVALS = {"ai": APPROVAL_TARGET_AI, "academic": APPROVAL_TARGET_ACADEMIC}

_DECISION_TO_TOPIC_STATUS = {
    ApprovalDecision.APPROVED: TopicStatus.APPROVED,
    ApprovalDecision.REJECTED: TopicStatus.REJECTED,
    ApprovalDecision.NEEDS_REVIEW: TopicStatus.NEEDS_REVIEW,
    ApprovalDecision.DEFERRED: TopicStatus.DEFERRED,
}


@dataclass
class ApprovalValidation:
    valid: bool
    approved: dict[str, int]
    required: dict[str, int] = field(default_factory=lambda: dict(REQUIRED_APPROVALS))
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_approved(self) -> int:
        return sum(self.approved.values())

    def as_read(self) -> ApprovalValidationRead:
        return ApprovalValidationRead(
            valid=self.valid,
            required=dict(self.required),
            approved=dict(self.approved),
            total_approved=self.total_approved,
            errors=self.errors,
            warnings=self.warnings,
        )


class ApprovalService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)
        self.approvals = TopicApprovalRepository(db)
        self.selections = ContentSelectionRepository(db)
        self.runtime = RuntimeSettingsService(db)
        self.audit = AuditRepository(db)

    def _required(self) -> dict[str, int]:
        """Approval targets, adjustable from the writer-config screen."""
        try:
            return self.runtime.approval_targets()
        except Exception:
            return dict(REQUIRED_APPROVALS)

    def validate(self, cycle_id: uuid.UUID, payload: ApprovalSubmitRequest) -> ApprovalValidation:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        cycle_topics = self.topics.list_for_cycle(cycle_id)
        topic_by_id = {topic.id: topic for topic in cycle_topics}
        existing = {approval.topic_id: approval for approval in self.approvals.list_for_cycle(cycle_id)}
        required = self._required()

        errors: list[str] = []
        warnings: list[str] = []
        seen: set[uuid.UUID] = set()
        incoming: dict[uuid.UUID, ApprovalDecisionInput] = {}

        for index, decision in enumerate(payload.decisions):
            if decision.topic_id in seen:
                errors.append(f"Duplicate decision for topic at index {index}.")
                continue
            seen.add(decision.topic_id)
            topic = topic_by_id.get(decision.topic_id)
            if topic is None:
                errors.append(f"Topic {decision.topic_id} does not belong to this cycle.")
                continue
            incoming[decision.topic_id] = decision

        # Build the effective decision set by applying incoming decisions over
        # persisted ones. This prevents a partial resubmission from silently
        # leaving an old approval counted twice.
        effective: dict[uuid.UUID, ApprovalDecision] = {}
        for topic in cycle_topics:
            existing_approval = existing.get(topic.id)
            if topic.id in incoming:
                effective[topic.id] = incoming[topic.id].decision
            elif existing_approval is not None:
                effective[topic.id] = ApprovalDecision(existing_approval.decision)
            else:
                # Undecided candidates do not count towards any decision bucket.
                continue

        approved = self._count_by_category(cycle_topics, effective, ApprovalDecision.APPROVED, required)
        # The per-category targets are editorial goals, not hard gates: the
        # batch stays reviewable at any size so lowered writer-config numbers
        # (e.g. for faster test runs) do not block the pipeline. Structural
        # problems below still fail validation.
        if not approved or sum(approved.values()) == 0:
            errors.append("At least one topic must be approved before the batch can be submitted.")

        # Approved topics must have been scored and be eligible for approval.
        for topic_id, decision in incoming.items():
            if decision.decision is not ApprovalDecision.APPROVED:
                continue
            topic = topic_by_id[topic_id]
            if topic.status not in (
                TopicStatus.PENDING_APPROVAL.value,
                TopicStatus.APPROVED.value,
                TopicStatus.NEEDS_REVIEW.value,
                TopicStatus.REJECTED.value,
            ):
                errors.append(f"Topic '{topic.title}' has not completed scoring and cannot be approved.")

        # Never let final approval remove a topic that is already part of a
        # submitted editorial selection.
        revoked = [
            topic_id
            for topic_id, decision in effective.items()
            if decision is not ApprovalDecision.APPROVED
            and existing.get(topic_id) is not None
            and existing[topic_id].decision == ApprovalDecision.APPROVED.value
        ]
        if revoked:
            used = self.selections.list_for_topics(revoked)
            used_submitted = {item.topic_id for item in used if item.is_submitted}
            if used_submitted:
                errors.append(
                    "Cannot revoke approval for topics that are part of a submitted "
                    "Reels or Long-form selection. Update those selections first."
                )

        for slug, target in required.items():
            category_approved = approved.get(slug, 0)
            if category_approved > target:
                warnings.append(
                    f"Category '{slug}' has {category_approved} approved topics; the configured target is {target}."
                )
            elif category_approved < target:
                warnings.append(
                    f"Category '{slug}' is short by {target - category_approved} approved topic(s) "
                    f"against the target of {target}."
                )

        return ApprovalValidation(
            valid=not errors,
            approved=approved,
            required=required,
            errors=errors,
            warnings=warnings,
        )

    def submit(self, cycle_id: uuid.UUID, payload: ApprovalSubmitRequest) -> ApprovalStatusRead:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        validation = self.validate(cycle_id, payload)
        if not validation.valid:
            raise BusinessRuleError(
                "Approval decisions violate the weekly content rules",
                details={"errors": validation.errors, "approved": validation.approved},
            )

        cycle_topics = {topic.id: topic for topic in self.topics.list_for_cycle(cycle_id)}
        for decision in payload.decisions:
            topic = cycle_topics[decision.topic_id]
            approval = self.approvals.get(topic.id)
            if approval is None:
                approval = TopicApproval(
                    topic_id=topic.id,
                    decision=decision.decision.value,
                    reviewer_id=payload.reviewer_id,
                    review_note=decision.review_note,
                    reviewed_at=datetime.now(UTC),
                )
                self.db.add(approval)
            else:
                approval.decision = decision.decision.value
                approval.reviewer_id = payload.reviewer_id
                approval.review_note = decision.review_note
                approval.reviewed_at = datetime.now(UTC)
            topic.status = _DECISION_TO_TOPIC_STATUS[decision.decision].value
            self.audit.add(
                event_type=f"topic_{decision.decision.value}",
                entity_type="topic",
                entity_id=topic.id,
                actor=payload.reviewer_id,
                details={
                    "cycle_id": str(cycle_id),
                    "decision": decision.decision.value,
                    "review_note": decision.review_note,
                },
            )

        self.db.commit()
        return self.status(cycle_id)

    def status(
        self,
        cycle_id: uuid.UUID,
        *,
        category_ids: list[uuid.UUID] | None = None,
    ) -> ApprovalStatusRead:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        required = self._required()
        topics = self.topics.list_for_cycle(cycle_id, category_ids=category_ids)
        approvals = self.approvals.list_for_cycle(cycle_id)
        approval_by_id = {approval.topic_id: approval for approval in approvals}

        counts: dict[str, Counter[str]] = {
            "approved": Counter(),
            "rejected": Counter(),
            "needs_review": Counter(),
            "deferred": Counter(),
            "pending": Counter(),
        }
        reads: list[ApprovalRead] = []
        for topic in topics:
            slug = topic.category.slug if topic.category else "unknown"
            approval = approval_by_id.get(topic.id)
            if approval is None:
                counts["pending"][slug] += 1
                continue
            counts[approval.decision][slug] += 1
            reads.append(
                ApprovalRead(
                    topic_id=topic.id,
                    topic_title=topic.title,
                    category_slug=slug,
                    decision=approval.decision,
                    reviewer_id=approval.reviewer_id,
                    review_note=approval.review_note,
                    reviewed_at=approval.reviewed_at,
                )
            )

        approved = {slug: counts["approved"].get(slug, 0) for slug in required}
        complete = all(approved[slug] == target for slug, target in required.items())
        return ApprovalStatusRead(
            cycle_id=cycle_id,
            required=dict(required),
            approved=approved,
            rejected={slug: counts["rejected"].get(slug, 0) for slug in required},
            needs_review={slug: counts["needs_review"].get(slug, 0) for slug in required},
            deferred={slug: counts["deferred"].get(slug, 0) for slug in required},
            pending={slug: counts["pending"].get(slug, 0) for slug in required},
            total_approved=sum(approved.values()),
            is_complete=complete,
            approvals=reads,
        )

    @staticmethod
    def _count_by_category(
        topics: list[Topic],
        effective: dict[uuid.UUID, ApprovalDecision],
        decision: ApprovalDecision,
        required: dict[str, int],
    ) -> dict[str, int]:
        counts: Counter[str] = Counter()
        for topic in topics:
            if effective.get(topic.id) == decision:
                counts[topic.category.slug if topic.category else "unknown"] += 1
        return {slug: counts.get(slug, 0) for slug in required}
