"""End-to-end weekly cycle with fake providers and the mock LLM."""

from __future__ import annotations

from sqlalchemy import func, select

from app.models.content import ContentItem
from app.models.discovery import DiscoveryCycle
from app.models.editorial import ContentSelection
from app.models.enums import ContentChannel, SelectionType, WorkflowStatus
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.schemas.approvals import ApprovalDecisionInput, ApprovalSubmitRequest
from app.services.approvals import ApprovalService
from app.services.content import ContentGenerationService
from app.services.discovery import DiscoveryService
from app.services.quality import QualityControlService
from app.services.research import ResearchService
from app.services.selections import SelectionService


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


def test_full_weekly_cycle_produces_72_items(
    db,
    seeded,
    fake_search,
    fake_fetcher,
    fake_extractor,
) -> None:
    cycle = DiscoveryCycle(
        status="pending",
        target_ai_count=30,
        target_academic_count=30,
        extra_metadata={},
    )
    db.add(cycle)
    db.commit()

    discovery_workflow = _workflow(db, cycle.id, "discovery")
    discovery = DiscoveryService(
        db,
        fake_search,
        sleep_between_queries=False,
    )
    discovery_result = discovery.execute(discovery_workflow)
    assert discovery_result.total_discovered == 60
    assert [stats.discovered for stats in discovery_result.categories] == [30, 30]
    assert discovery_result.status == "completed"

    from app.repositories.discovery import TopicRepository

    topics = TopicRepository(db).list_for_cycle(cycle.id)
    ai_topics = [topic for topic in topics if topic.category.slug == "ai"][:15]
    academic_topics = [topic for topic in topics if topic.category.slug == "academic"][:15]
    assert len(ai_topics) == len(academic_topics) == 15

    approvals = ApprovalService(db)
    decisions = [
        ApprovalDecisionInput(topic_id=topic.id, decision="approved")
        for topic in [*ai_topics, *academic_topics]
    ]
    approval_status = approvals.submit(
        cycle.id,
        ApprovalSubmitRequest(reviewer_id="approver", decisions=decisions),
    )
    assert approval_status.total_approved == 30
    assert approval_status.is_complete

    selections = SelectionService(db)
    reels_topics = [*ai_topics[:7], *academic_topics[:7]]
    long_form_topics = [*ai_topics[7:14], *academic_topics[7:14]]
    selections.submit(
        cycle.id,
        SelectionType.REELS.value,
        [topic.id for topic in reels_topics],
    )
    selections.submit(
        cycle.id,
        SelectionType.LONG_FORM.value,
        [topic.id for topic in long_form_topics],
    )

    research_workflow = _workflow(db, cycle.id, "research")
    research = ResearchService(
        db,
        search_provider=fake_search,
        fetcher=fake_fetcher,
        extractor=fake_extractor,
        llm_provider=MockLLMProvider(),
        sleep_between_queries=False,
    )
    research_result = research.ensure_cycle_research(cycle.id, research_workflow)
    assert research_result.counts["completed"] + research_result.counts["partial"] == 30
    assert research_result.counts["failed"] == 0

    content_workflow = _workflow(db, cycle.id, "content_generation")
    generation = ContentGenerationService(db, llm_provider=MockLLMProvider())
    content_result = generation.ensure_cycle_content(cycle.id, content_workflow)
    assert content_result.counts["generated"] == 72
    assert content_result.counts["failed"] == 0
    assert content_result.status == WorkflowStatus.COMPLETED.value

    items = list(db.scalars(select(ContentItem).where(ContentItem.discovery_cycle_id == cycle.id)))
    assert len(items) == 72
    channel_counts = dict(
        db.execute(
            select(ContentItem.channel, func.count(ContentItem.id))
            .where(ContentItem.discovery_cycle_id == cycle.id)
            .group_by(ContentItem.channel)
        ).all()
    )
    assert channel_counts == {
        ContentChannel.TELEGRAM.value: 30,
        ContentChannel.INSTAGRAM_REELS.value: 14,
        ContentChannel.BLOG.value: 14,
        ContentChannel.YOUTUBE.value: 14,
    }

    approved_ids = {topic.id for topic in [*ai_topics, *academic_topics]}
    telegram_ids = {
        item.topic_id for item in items if item.channel == ContentChannel.TELEGRAM.value
    }
    assert telegram_ids == approved_ids

    reels_ids = {item.topic_id for item in items if item.channel == ContentChannel.INSTAGRAM_REELS.value}
    assert reels_ids == {topic.id for topic in reels_topics}

    blog_ids = {item.topic_id for item in items if item.channel == ContentChannel.BLOG.value}
    youtube_ids = {item.topic_id for item in items if item.channel == ContentChannel.YOUTUBE.value}
    assert blog_ids == youtube_ids == {topic.id for topic in long_form_topics}

    quality_workflow = _workflow(db, cycle.id, "quality_check")
    quality_result = QualityControlService(db).run_cycle(cycle.id, quality_workflow)
    assert quality_result.passed + quality_result.failed == 72
    assert quality_result.failed == 0

    # Re-running generation is idempotent even after research and QC.
    repeat_workflow = _workflow(db, cycle.id, "content_generation")
    repeat = generation.ensure_cycle_content(cycle.id, repeat_workflow)
    assert repeat.counts["generated"] == 0
    assert repeat.counts["skipped"] == 72
    assert int(db.scalar(select(func.count()).select_from(ContentItem)) or 0) == 72

    # Long-form and Reels selections stay independent.
    reels_selection = db.scalars(
        select(ContentSelection).where(
            ContentSelection.discovery_cycle_id == cycle.id,
            ContentSelection.selection_type == SelectionType.REELS.value,
        )
    ).all()
    long_form_selection = db.scalars(
        select(ContentSelection).where(
            ContentSelection.discovery_cycle_id == cycle.id,
            ContentSelection.selection_type == SelectionType.LONG_FORM.value,
        )
    ).all()
    assert {row.topic_id for row in reels_selection} != {row.topic_id for row in long_form_selection}
