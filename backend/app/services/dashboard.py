"""Cycle dashboard aggregation."""

from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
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
from app.services.runtime_settings import RuntimeSettingsService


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
        runtime = RuntimeSettingsService(self.db)
        discovery_expected = runtime.discovery_targets()
        category_slugs = list(discovery_expected) or runtime.category_slugs()
        approval_expected = runtime.approval_targets()
        reels_expected = runtime.selection_targets(SelectionType.REELS.value)
        long_form_expected = runtime.selection_targets(SelectionType.LONG_FORM.value)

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
            discovery_expected=sum(discovery_expected.values()),
            approved={slug: approved_counts.get(slug, 0) for slug in category_slugs},
            approval_expected=approval_expected,
            reels={slug: reels_counts.get(slug, 0) for slug in category_slugs},
            reels_expected=reels_expected,
            long_form={slug: long_form_counts.get(slug, 0) for slug in category_slugs},
            long_form_expected=long_form_expected,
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
