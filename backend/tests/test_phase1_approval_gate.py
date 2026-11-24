"""Phase 1: approval gate hardening.

Deep Research must never start for an unapproved topic; defer is a first-class
decision; every human decision writes an audit event.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.models.discovery import DiscoveryCycle, Topic
from app.models.enums import ApprovalDecision, DiscoveryCycleStatus, TopicStatus, WorkflowStatus
from app.models.intelligence import AuditEvent
from app.models.workflow import WorkflowRun
from app.seed import seed_all
from app.services.approvals import ApprovalService
from app.services.research import ResearchService


def _cycle_with_topic(db: Session, seeded, *, status: str) -> tuple[DiscoveryCycle, Topic]:
    seed_all(db)
    from app.models.catalog import Category

    ai = db.scalar(select(Category).where(Category.slug == "ai"))
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=1,
        target_academic_count=1,
        extra_metadata={"fixture": True},
    )
    db.add(cycle)
    db.flush()
    topic = Topic(
        discovery_cycle_id=cycle.id,
        category_id=ai.id,
        title="موضوع آزمایشی گیت تأیید",
        normalized_title="موضوع آزمایشی گیت تأیید",
        status=status,
        scores={"trend": 80, "relevance": 80, "educational_value": 80, "audience_interest": 80, "course_relevance": 80},
        overall_score=80,
        source_metadata={"provider": "fake"},
    )
    db.add(topic)
    db.commit()
    return cycle, topic


def test_research_guard_blocks_unapproved_topic(db: Session, seeded) -> None:
    from app.models.enums import TopicStatus as TS

    cycle, topic = _cycle_with_topic(db, seeded, status=TS.PENDING_APPROVAL.value)
    workflow = WorkflowRun(
        workflow_type="research",
        discovery_cycle_id=cycle.id,
        status=WorkflowStatus.PENDING.value,
    )
    db.add(workflow)
    db.commit()

    service = ResearchService(db, search_provider=None, llm_provider=None)
    with pytest.raises(BusinessRuleError) as excinfo:
        service.research_topic(topic, workflow=workflow)
    assert "human approval" in str(excinfo.value)


def test_deferred_decision_sets_topic_status_and_audits(db: Session, approved_cycle) -> None:
    # A pending candidate that the reviewer wants to postpone.
    from sqlalchemy import select as _select

    pending = db.scalar(
        _select(Topic).where(
            Topic.discovery_cycle_id == approved_cycle.cycle.id,
            Topic.status == TopicStatus.PENDING_APPROVAL.value,
        )
    )
    assert pending is not None

    service = ApprovalService(db)
    from app.schemas.approvals import ApprovalSubmitRequest

    status = service.submit(
        approved_cycle.cycle.id,
        ApprovalSubmitRequest(
            reviewer_id="human-1",
            decisions=[
                {
                    "topic_id": pending.id,
                    "decision": ApprovalDecision.DEFERRED.value,
                    "review_note": "بعداً بررسی می‌شود",
                }
            ],
        ),
    )
    assert sum(status.deferred.values()) >= 1
    db.refresh(pending)
    assert pending.status == TopicStatus.DEFERRED.value
    events = list(
        db.scalars(
            select(AuditEvent).where(AuditEvent.entity_type == "topic", AuditEvent.entity_id == pending.id)
        )
    )
    assert any(event.event_type == "topic_deferred" for event in events)
