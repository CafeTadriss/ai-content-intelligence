"""Cycle dashboard aggregation."""

from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.domain.rules import (
    APPROVAL_TARGET_ACADEMIC,
    APPROVAL_TARGET_AI,
    DISCOVERY_TARGET_TOTAL,
    LONG_FORM_TARGET_ACADEMIC,
    LONG_FORM_TARGET_AI,
    REELS_TARGET_ACADEMIC,
    REELS_TARGET_AI,
)
from app.models.enums import SelectionType
from app.providers.llm.mock import MockLLMProvider
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository, WorkflowRunRepository
from app.repositories.editorial import ContentSelectionRepository
from app.repositories.research import ResearchRepository
from app.schemas.content import (
    ChannelProgressRead,
    DashboardPipelineRead,
    DashboardRead,
    QualitySummaryRead,
)
from app.schemas.workflows import WorkflowRead
from app.services.content import ContentGenerationService
from app.services.quality import QualityControlService


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)
        self.selections = ContentSelectionRepository(db)
        self.research = ResearchRepository(db)
        self.workflows = WorkflowRunRepository(db)

    def get(self, cycle_id: uuid.UUID) -> DashboardRead:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        all_topics = self.topics.list_for_cycle(cycle_id)
        approved = self.topics.list_approved(cycle_id)
        approved_counts = Counter(topic.category.slug if topic.category else "unknown" for topic in approved)

        reels_rows = self.selections.list_for_cycle(cycle_id, SelectionType.REELS.value)
        long_form_rows = self.selections.list_for_cycle(cycle_id, SelectionType.LONG_FORM.value)
        reels_counts = Counter(row.category.slug if row.category else "unknown" for row in reels_rows)
        long_form_counts = Counter(row.category.slug if row.category else "unknown" for row in long_form_rows)

        research_completed = sum(1 for topic in approved if self.research.latest_brief_for_topic(topic.id) is not None)

        content_service = ContentGenerationService(
            self.db,
            llm_provider=MockLLMProvider(),
        )
        progress = content_service.progress(cycle_id)
        quality_service = QualityControlService(self.db)
        quality = quality_service.summary(cycle_id)

        workflows, _ = self.workflows.list(cycle_id=cycle_id, limit=20)
        by_channel = {
            channel: ChannelProgressRead(
                expected=progress["expected_by_channel"].get(channel, 0),
                total=bucket["total"],
                by_status=bucket["by_status"],
            )
            for channel, bucket in progress["by_channel"].items()
        }

        pipeline = DashboardPipelineRead(
            discovery_total=len(all_topics),
            discovery_expected=DISCOVERY_TARGET_TOTAL,
            approved={slug: approved_counts.get(slug, 0) for slug in ("ai", "academic")},
            approval_expected={"ai": APPROVAL_TARGET_AI, "academic": APPROVAL_TARGET_ACADEMIC},
            reels={slug: reels_counts.get(slug, 0) for slug in ("ai", "academic")},
            reels_expected={"ai": REELS_TARGET_AI, "academic": REELS_TARGET_ACADEMIC},
            long_form={slug: long_form_counts.get(slug, 0) for slug in ("ai", "academic")},
            long_form_expected={"ai": LONG_FORM_TARGET_AI, "academic": LONG_FORM_TARGET_ACADEMIC},
            research_completed=research_completed,
            research_expected=len(approved),
        )
        return DashboardRead(
            cycle_id=cycle_id,
            cycle_status=cycle.status,
            pipeline=pipeline,
            content_totals=progress["totals"],
            content_by_channel=by_channel,
            quality=QualitySummaryRead(**quality),
            workflows=[WorkflowRead.model_validate(workflow) for workflow in workflows],
        )


__all__ = ["DashboardService"]
