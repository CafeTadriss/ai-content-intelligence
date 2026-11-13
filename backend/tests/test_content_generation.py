"""Content generation and deterministic QC integration tests."""

from __future__ import annotations

from sqlalchemy import func, select

from app.models.content import ContentItem, QualityCheck
from app.models.enums import ContentChannel, ContentItemStatus, WorkflowStatus
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.services.content import ContentGenerationService
from app.services.quality import QualityControlService


def _workflow(db, cycle_id, workflow_type: str) -> WorkflowRun:  # noqa: ANN001
    workflow = WorkflowRun(
        workflow_type=workflow_type,
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.PENDING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()
    return workflow


def test_generation_derives_exactly_72_items(db, approved_cycle) -> None:
    workflow = _workflow(db, approved_cycle.cycle.id, "content_generation")
    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    result = service.ensure_cycle_content(approved_cycle.cycle.id, workflow)

    assert result.status == WorkflowStatus.COMPLETED.value
    assert result.counts["total"] == 72
    assert result.counts["generated"] == 72
    assert result.counts["failed"] == 0

    counts = dict(
        db.execute(
            select(ContentItem.channel, func.count(ContentItem.id)).group_by(ContentItem.channel)
        ).all()
    )
    assert counts == {
        ContentChannel.TELEGRAM.value: 30,
        ContentChannel.INSTAGRAM_REELS.value: 14,
        ContentChannel.BLOG.value: 14,
        ContentChannel.YOUTUBE.value: 14,
    }

    items = list(db.scalars(select(ContentItem)))
    assert all(item.status == ContentItemStatus.GENERATED.value for item in items)
    assert all(item.research_brief_id is not None for item in items)
    assert all(item.research_brief_version == 1 for item in items)
    assert {item.prompt_name for item in items} == {
        "telegram_ai",
        "telegram_academic",
        "reels",
        "blog",
        "youtube",
    }

    telegram_topics = {
        item.topic_id for item in items if item.channel == ContentChannel.TELEGRAM.value
    }
    assert telegram_topics == {topic.id for topic in approved_cycle.approved}

    blog_topics = {item.topic_id for item in items if item.channel == ContentChannel.BLOG.value}
    youtube_topics = {item.topic_id for item in items if item.channel == ContentChannel.YOUTUBE.value}
    assert blog_topics == youtube_topics
    assert len(blog_topics) == 14


def test_generation_is_idempotent(db, approved_cycle) -> None:
    service = ContentGenerationService(db, llm_provider=MockLLMProvider())
    first = service.ensure_cycle_content(
        approved_cycle.cycle.id,
        _workflow(db, approved_cycle.cycle.id, "content_generation"),
    )
    second = service.ensure_cycle_content(
        approved_cycle.cycle.id,
        _workflow(db, approved_cycle.cycle.id, "content_generation"),
    )
    assert first.counts["generated"] == 72
    assert second.counts["generated"] == 0
    assert second.counts["skipped"] == 72
    assert int(db.scalar(select(func.count()).select_from(ContentItem)) or 0) == 72


def test_quality_control_persists_results(db, approved_cycle) -> None:
    generation = ContentGenerationService(db, llm_provider=MockLLMProvider())
    generation.ensure_cycle_content(
        approved_cycle.cycle.id,
        _workflow(db, approved_cycle.cycle.id, "content_generation"),
    )
    workflow = _workflow(db, approved_cycle.cycle.id, "quality_check")
    quality = QualityControlService(db)
    result = quality.run_cycle(approved_cycle.cycle.id, workflow)

    assert result.passed + result.failed == 72
    assert result.status in {WorkflowStatus.COMPLETED.value, WorkflowStatus.PARTIAL.value}
    assert int(db.scalar(select(func.count()).select_from(QualityCheck)) or 0) == 72

    summary = quality.summary(approved_cycle.cycle.id)
    assert summary["items"] == 72
    assert summary["checks"] == 72
    assert summary["passed"] + summary["failed"] == 72

    # Every failure must include an explanation and an actionable correction.
    failed_checks = list(db.scalars(select(QualityCheck).where(QualityCheck.status == "failed")))
    for check in failed_checks:
        assert check.explanation
        assert check.suggested_corrections
