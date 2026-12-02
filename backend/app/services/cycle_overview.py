"""Aggregated, read-only cycle overviews for the cycle list and workspace.

Every number here is derived from persisted rows. The overview deliberately does
not invent targets: targets stay in the writer/runtime settings and are returned
by the existing cycle payload, while the counters describe what actually
happened in the cycle.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.content import ContentItem
from app.models.discovery import DiscoveryCycle, Topic
from app.models.editorial import ContentSelection
from app.models.enums import ContentItemStatus, SourceProcessingStatus, TopicStatus
from app.models.intelligence import TopicCluster
from app.models.sources import InputSource
from app.models.workflow import WorkflowRun
from app.repositories.discovery import DiscoveryCycleRepository
from app.schemas.discovery import CycleOverviewRead, CycleStatsRead

_PENDING_TOPIC_STATUSES = (
    TopicStatus.DISCOVERED.value,
    TopicStatus.PROCESSED.value,
    TopicStatus.SCORED.value,
    TopicStatus.PENDING_APPROVAL.value,
    TopicStatus.NEEDS_REVIEW.value,
    TopicStatus.DEFERRED.value,
)
_PROCESSED_SOURCE_STATUSES = (
    SourceProcessingStatus.SUCCESS.value,
    SourceProcessingStatus.PARTIAL_SUCCESS.value,
    SourceProcessingStatus.DUPLICATE.value,
)
_CONTENT_REVIEW_STATUSES = (
    ContentItemStatus.GENERATED.value,
    ContentItemStatus.QUALITY_CHECK.value,
    ContentItemStatus.REVIEW.value,
)


def _max_dt(*values: datetime | None) -> datetime | None:
    present = [value for value in values if value is not None]
    return max(present) if present else None


class CycleOverviewService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list(self, *, limit: int = 20, offset: int = 0) -> tuple[list[CycleOverviewRead], int]:
        cycles, total = DiscoveryCycleRepository(self.db).list(limit=limit, offset=offset)
        return self._with_stats(cycles), total

    def get(self, cycle_id: uuid.UUID) -> CycleOverviewRead | None:
        cycle = DiscoveryCycleRepository(self.db).get(cycle_id)
        if cycle is None:
            return None
        return self._with_stats([cycle])[0]

    # -- aggregation -------------------------------------------------------

    def _with_stats(self, cycles: list[DiscoveryCycle]) -> list[CycleOverviewRead]:
        if not cycles:
            return []
        ids = [cycle.id for cycle in cycles]
        topic_rows = {
            row[0]: row
            for row in self.db.execute(
                select(
                    Topic.discovery_cycle_id,
                    func.count(Topic.id),
                    func.count(Topic.id).filter(Topic.status == TopicStatus.APPROVED.value),
                    func.count(Topic.id).filter(Topic.status.in_(_PENDING_TOPIC_STATUSES)),
                    func.max(Topic.updated_at),
                )
                .where(Topic.discovery_cycle_id.in_(ids))
                .group_by(Topic.discovery_cycle_id)
            )
        }
        cluster_counts = dict(
            self.db.execute(
                select(TopicCluster.discovery_cycle_id, func.count(TopicCluster.id))
                .where(TopicCluster.discovery_cycle_id.in_(ids))
                .group_by(TopicCluster.discovery_cycle_id)
            ).all()
        )
        content_rows = {
            row[0]: row
            for row in self.db.execute(
                select(
                    ContentItem.discovery_cycle_id,
                    func.count(ContentItem.id),
                    func.count(ContentItem.id).filter(ContentItem.status == ContentItemStatus.APPROVED.value),
                    func.count(ContentItem.id).filter(ContentItem.status.in_(_CONTENT_REVIEW_STATUSES)),
                    func.max(ContentItem.updated_at),
                )
                .where(ContentItem.discovery_cycle_id.in_(ids))
                .group_by(ContentItem.discovery_cycle_id)
            )
        }
        selection_counts = dict(
            self.db.execute(
                select(ContentSelection.discovery_cycle_id, func.count(ContentSelection.id))
                .where(ContentSelection.discovery_cycle_id.in_(ids))
                .group_by(ContentSelection.discovery_cycle_id)
            ).all()
        )

        # Sources are attached through the shared input contract's discovery
        # metadata, so the aggregate keys on that JSON field.
        source_key = InputSource.discovery["cycle_id"].astext
        source_rows = {
            row[0]: row
            for row in self.db.execute(
                select(
                    source_key,
                    func.count(InputSource.id),
                    func.count(InputSource.id).filter(
                        InputSource.processing_status.in_(_PROCESSED_SOURCE_STATUSES)
                    ),
                    func.max(InputSource.created_at),
                )
                .where(source_key.in_([str(cycle_id) for cycle_id in ids]))
                .group_by(source_key)
            )
        }

        workflows = list(
            self.db.scalars(
                select(WorkflowRun)
                .where(WorkflowRun.discovery_cycle_id.in_(ids))
                .order_by(WorkflowRun.created_at.desc())
            )
        )
        latest_workflow: dict[uuid.UUID, WorkflowRun] = {}
        workflow_activity: dict[uuid.UUID, datetime] = {}
        for workflow in workflows:
            if workflow.discovery_cycle_id is None:
                continue
            latest_workflow.setdefault(workflow.discovery_cycle_id, workflow)
            workflow_activity[workflow.discovery_cycle_id] = _max_dt(
                workflow_activity.get(workflow.discovery_cycle_id),
                workflow.created_at,
                workflow.completed_at,
            )

        overviews: list[CycleOverviewRead] = []
        for cycle in cycles:
            topics = topic_rows.get(cycle.id)
            content = content_rows.get(cycle.id)
            sources = source_rows.get(str(cycle.id))
            stats = CycleStatsRead(
                sources_total=int(sources[1]) if sources else 0,
                sources_processed=int(sources[2]) if sources else 0,
                opportunities_total=int(cluster_counts.get(cycle.id, 0)),
                topics_total=int(topics[1]) if topics else 0,
                topics_approved=int(topics[2]) if topics else 0,
                topics_pending=int(topics[3]) if topics else 0,
                selections_total=int(selection_counts.get(cycle.id, 0)),
                content_total=int(content[1]) if content else 0,
                content_approved=int(content[2]) if content else 0,
                content_pending_review=int(content[3]) if content else 0,
            )
            stats.pending_actions = stats.topics_pending + stats.content_pending_review
            stats.progress_percent = _progress(stats)
            stats.current_stage = _stage(stats, cycle.status)
            stats.last_activity = _max_dt(
                cycle.created_at,
                topics[4] if topics else None,
                content[4] if content else None,
                sources[3] if sources else None,
                workflow_activity.get(cycle.id),
            )
            overview = CycleOverviewRead.model_validate(cycle)
            overview.stats = stats
            overviews.append(overview)
        return overviews


def _progress(stats: CycleStatsRead) -> int:
    milestones = (
        stats.sources_total > 0,
        stats.topics_total > 0,
        stats.topics_approved > 0,
        stats.selections_total > 0,
        stats.content_total > 0,
        stats.content_total > 0 and stats.content_pending_review == 0,
        stats.content_approved > 0,
    )
    return round(100 * sum(1 for done in milestones if done) / len(milestones))


def _stage(stats: CycleStatsRead, status: str) -> str:
    if status == "failed":
        return "نیازمند بررسی"
    if status == "cancelled":
        return "لغوشده"
    # Downstream rows can exist even when the cycle's sources were recorded
    # before source-to-cycle binding existed; never report «ورود منابع» for a
    # cycle that already has topics or content.
    if stats.topics_total == 0:
        return "ورود منابع" if stats.sources_total == 0 else "کشف موضوع"
    if stats.topics_pending > 0:
        return "تأیید موضوعات"
    if stats.selections_total == 0:
        return "انتخاب کانال"
    if stats.content_total == 0:
        return "تولید محتوا"
    if stats.content_pending_review > 0:
        return "بازبینی محتوا"
    if stats.content_approved < stats.content_total:
        return "کنترل کیفیت"
    return "آماده انتشار"


__all__ = ["CycleOverviewService"]
