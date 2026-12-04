"""Unified topic decisions and explicit channel selection."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.models.content import ContentItem
from app.models.editorial import TopicApproval
from app.models.enums import ContentChannel, TopicStatus, WorkflowType
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.services.content import ContentGenerationService
from app.services.topic_channels import TopicChannelService


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_explicit_channels_are_authoritative_for_planning(db, approved_cycle) -> None:
    topic = approved_cycle.ai_topics[0]
    topic.selected_channels = ["telegram"]
    db.commit()

    planner = ContentGenerationService(db, llm_provider=MockLLMProvider())
    tasks = planner.build_plan(approved_cycle.cycle.id)

    channels = {task.channel for task in tasks if task.topic.id == topic.id}
    assert channels == {ContentChannel.TELEGRAM}

    # The same topic was in the Reels fixture selection, so the legacy plan
    # would have included it; only the explicit list removes that item.
    expected = planner._expected_counts(approved_cycle.cycle.id)
    assert expected[ContentChannel.TELEGRAM.value] == 30
    assert expected[ContentChannel.INSTAGRAM_REELS.value] == 13
    assert expected[ContentChannel.BLOG.value] == 14


def test_explicit_channels_can_add_long_form_without_selection(db, approved_cycle) -> None:
    topic = approved_cycle.ai_topics[14]  # not part of either selection
    topic.selected_channels = ["telegram", "blog", "youtube"]
    db.commit()

    tasks = ContentGenerationService(db, llm_provider=MockLLMProvider()).build_plan(
        approved_cycle.cycle.id
    )
    channels = {task.channel for task in tasks if task.topic.id == topic.id}
    assert channels == {
        ContentChannel.TELEGRAM,
        ContentChannel.BLOG,
        ContentChannel.YOUTUBE,
    }


def test_quick_approve_records_channels_and_starts_generation(db, approved_cycle) -> None:
    topic = approved_cycle.ai_topics[0]
    topic.status = TopicStatus.PENDING_APPROVAL.value
    db.commit()

    service = TopicChannelService(db)
    first = service.quick_decision(
        approved_cycle.cycle.id,
        topic.id,
        decision="approve",
        channels=None,
        actor="ai-manager",
    )

    db.refresh(topic)
    assert topic.status == TopicStatus.APPROVED.value
    assert topic.selected_channels == ["telegram", "instagram_reels"]
    assert first.generation_started is True
    assert first.generation_workflow_id is not None

    approvals = db.scalar(
        select(func.count())
        .select_from(TopicApproval)
        .where(TopicApproval.topic_id == topic.id)
    )
    assert approvals == 1

    # Repeating the action is idempotent: the approval row is updated, not
    # duplicated, and no second workflow starts while one is pending.
    second = service.quick_decision(
        approved_cycle.cycle.id,
        topic.id,
        decision="approve",
        channels=None,
        actor="ai-manager",
    )
    assert second.generation_started is False
    db.expire_all()
    assert (
        db.scalar(
            select(func.count())
            .select_from(TopicApproval)
            .where(TopicApproval.topic_id == topic.id)
        )
        == 1
    )
    active = list(
        db.scalars(
            select(WorkflowRun).where(
                WorkflowRun.workflow_type == WorkflowType.CONTENT_GENERATION.value,
                WorkflowRun.discovery_cycle_id == approved_cycle.cycle.id,
            )
        )
    )
    assert len(active) == 1


def test_quick_approve_with_custom_channels(db, approved_cycle) -> None:
    topic = approved_cycle.ai_topics[1]
    topic.status = TopicStatus.PENDING_APPROVAL.value
    db.commit()

    service = TopicChannelService(db)
    result = service.quick_decision(
        approved_cycle.cycle.id,
        topic.id,
        decision="approve_long_form",
        channels=["telegram", "youtube"],
        actor="ai-manager",
    )
    db.refresh(topic)
    assert result.selected_channels == ["telegram", "youtube"]
    assert topic.selected_channels == ["telegram", "youtube"]


def test_quick_reject_never_creates_content(db, approved_cycle) -> None:
    from app.models.discovery import Topic

    topic = db.scalars(
        select(Topic)
        .where(
            Topic.discovery_cycle_id == approved_cycle.cycle.id,
            Topic.status == TopicStatus.PENDING_APPROVAL.value,
        )
        .limit(1)
    ).first()
    assert topic is not None
    topic.status = TopicStatus.PENDING_APPROVAL.value
    db.commit()

    service = TopicChannelService(db)
    result = service.quick_decision(
        approved_cycle.cycle.id,
        topic.id,
        decision="reject",
        channels=None,
        actor="ai-manager",
        review_note="خارج از دامنه",
    )

    db.refresh(topic)
    assert result.status == TopicStatus.REJECTED.value
    assert topic.selected_channels == []
    assert (
        db.scalar(
            select(func.count())
            .select_from(ContentItem)
            .where(ContentItem.topic_id == topic.id)
        )
        == 0
    )


def test_channel_update_is_blocked_while_generation_is_active(db, approved_cycle) -> None:
    topic = approved_cycle.ai_topics[0]
    db.add(
        WorkflowRun(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            discovery_cycle_id=approved_cycle.cycle.id,
            status="running",
            progress=1,
            extra_metadata={},
        )
    )
    db.commit()

    service = TopicChannelService(db)
    try:
        service.set_channels(
            approved_cycle.cycle.id,
            topic.id,
            ["telegram"],
            actor="ai-manager",
        )
    except Exception as exc:
        assert "تولید محتوا" in str(exc)
    else:  # pragma: no cover - the guard must fire
        raise AssertionError("channel change must not race an active generation")


def test_api_channel_selection_respects_category_scope(
    rbac_client, approved_cycle
) -> None:
    client, tokens, _ = rbac_client
    ai_topic = approved_cycle.ai_topics[0]

    foreign = client.patch(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/topics/{ai_topic.id}/channels",
        json={"channels": ["telegram"], "actor": "academic-manager"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign.status_code == 403

    allowed = client.patch(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/topics/{ai_topic.id}/channels",
        json={"channels": ["telegram"], "actor": "ai-manager"},
        headers=_headers(tokens["ai"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["selected_channels"] == ["telegram"]


def test_api_quick_decision_rejects_unknown_channel(rbac_client, approved_cycle, db) -> None:
    client, tokens, _ = rbac_client
    topic = approved_cycle.ai_topics[0]
    topic.status = TopicStatus.PENDING_APPROVAL.value
    db.commit()

    invalid = client.post(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/topics/{topic.id}/decision",
        json={
            "decision": "approve",
            "reviewer_id": "ai-manager",
            "channels": ["telegram", "myspace"],
        },
        headers=_headers(tokens["ai"]),
    )
    assert invalid.status_code == 422, invalid.text

    valid = client.post(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/topics/{topic.id}/decision",
        json={
            "decision": "approve",
            "reviewer_id": "ai-manager",
            "channels": ["telegram", "blog"],
            "review_note": "فقط تلگرام و بلاگ",
        },
        headers=_headers(tokens["ai"]),
    )
    assert valid.status_code == 200, valid.text
    body = valid.json()
    assert body["selected_channels"] == ["telegram", "blog"]
    assert body["status"] == TopicStatus.APPROVED.value
    assert body["generation_started"] is True
    assert uuid.UUID(body["generation_workflow_id"]) is not None
