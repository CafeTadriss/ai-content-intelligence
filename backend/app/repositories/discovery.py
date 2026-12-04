"""Persistence for discovery cycles, topics and workflow runs."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session, selectinload

from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.enums import TopicStatus, WorkflowStatus
from app.models.workflow import WorkflowRun


class DiscoveryCycleRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        scope_filter=None,
    ) -> tuple[list[DiscoveryCycle], int]:
        filters = [scope_filter] if scope_filter is not None else []
        total = int(
            self.db.scalar(select(func.count()).select_from(DiscoveryCycle).where(*filters)) or 0
        )
        stmt = (
            select(DiscoveryCycle)
            .where(*filters)
            .order_by(DiscoveryCycle.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.db.scalars(stmt)), total

    def get(self, cycle_id: uuid.UUID) -> DiscoveryCycle | None:
        return self.db.get(DiscoveryCycle, cycle_id)

    def latest(self) -> DiscoveryCycle | None:
        return self.db.scalar(select(DiscoveryCycle).order_by(DiscoveryCycle.created_at.desc()).limit(1))

    def add(self, cycle: DiscoveryCycle) -> DiscoveryCycle:
        self.db.add(cycle)
        self.db.flush()
        return cycle

    def count_topics_by_category(self, cycle_id: uuid.UUID) -> dict[uuid.UUID, int]:
        stmt = (
            select(Topic.category_id, func.count(Topic.id))
            .where(Topic.discovery_cycle_id == cycle_id)
            .group_by(Topic.category_id)
        )
        return {category_id: int(count) for category_id, count in self.db.execute(stmt)}


class TopicRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, topic_id: uuid.UUID, *, with_sources: bool = True) -> Topic | None:
        stmt = select(Topic).where(Topic.id == topic_id)
        if with_sources:
            stmt = stmt.options(
                selectinload(Topic.sources),
                selectinload(Topic.category),
                selectinload(Topic.original_keyword),
            )
        return self.db.scalar(stmt)

    def find(self, *, cycle_id: uuid.UUID, category_id: uuid.UUID, normalized_title: str) -> Topic | None:
        stmt = select(Topic).where(
            Topic.discovery_cycle_id == cycle_id,
            Topic.category_id == category_id,
            Topic.normalized_title == normalized_title,
        )
        return self.db.scalar(stmt)

    def list(
        self,
        *,
        cycle_id: uuid.UUID,
        category_id: uuid.UUID | None = None,
        category_ids: Sequence[uuid.UUID] | None = None,
        status: str | None = None,
        statuses: Sequence[str] | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Topic], int]:
        filters = [Topic.discovery_cycle_id == cycle_id]
        if category_id is not None:
            filters.append(Topic.category_id == category_id)
        if category_ids is not None:
            filters.append(Topic.category_id.in_(list(category_ids)))
        if status is not None:
            filters.append(Topic.status == status)
        if statuses:
            filters.append(Topic.status.in_(list(statuses)))
        if search:
            filters.append(Topic.title.ilike(f"%{search.strip()}%"))

        total = int(self.db.scalar(select(func.count()).select_from(Topic).where(*filters)) or 0)
        stmt = (
            select(Topic)
            .where(*filters)
            .options(
                selectinload(Topic.sources),
                selectinload(Topic.category),
                selectinload(Topic.original_keyword),
            )
            .order_by(Topic.overall_score.desc(), Topic.title)
            .limit(limit)
            .offset(offset)
        )
        return list(self.db.scalars(stmt)), total

    def list_for_cycle(
        self,
        cycle_id: uuid.UUID,
        *,
        with_sources: bool = False,
        category_ids: list[uuid.UUID] | None = None,
    ) -> list[Topic]:
        stmt = select(Topic).where(Topic.discovery_cycle_id == cycle_id).order_by(Topic.title)
        if category_ids is not None:
            stmt = stmt.where(Topic.category_id.in_(category_ids))
        if with_sources:
            stmt = stmt.options(
                selectinload(Topic.sources),
                selectinload(Topic.category),
                selectinload(Topic.original_keyword),
            )
        return list(self.db.scalars(stmt))

    def list_approved(
        self,
        cycle_id: uuid.UUID,
        *,
        category_ids: list[uuid.UUID] | None = None,
    ) -> list[Topic]:
        filters = [
            Topic.discovery_cycle_id == cycle_id,
            Topic.status == TopicStatus.APPROVED.value,
        ]
        if category_ids is not None:
            filters.append(Topic.category_id.in_(category_ids))
        return list(
            self.db.scalars(
                select(Topic)
                .where(*filters)
                .options(selectinload(Topic.category), selectinload(Topic.sources))
                .order_by(Topic.title)
            )
        )

    def list_by_ids(self, topic_ids: Sequence[uuid.UUID]) -> list[Topic]:
        if not topic_ids:
            return []
        return list(
            self.db.scalars(
                select(Topic)
                .where(Topic.id.in_(list(topic_ids)))
                .options(selectinload(Topic.category), selectinload(Topic.sources))
            )
        )

    def list_scorable(self, cycle_id: uuid.UUID) -> list[Topic]:
        return list(
            self.db.scalars(
                select(Topic)
                .where(
                    Topic.discovery_cycle_id == cycle_id,
                    Topic.status.in_(
                        [
                            TopicStatus.DISCOVERED.value,
                            TopicStatus.PROCESSED.value,
                            TopicStatus.SCORED.value,
                        ]
                    ),
                )
                .options(
                    selectinload(Topic.sources),
                    selectinload(Topic.category),
                    selectinload(Topic.original_keyword),
                )
            )
        )

    def add(self, topic: Topic) -> Topic:
        self.db.add(topic)
        self.db.flush()
        return topic


class TopicSourceRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_url(self, topic_id: uuid.UUID, url: str) -> TopicSource | None:
        return self.db.scalar(select(TopicSource).where(TopicSource.topic_id == topic_id, TopicSource.url == url))

    def add(self, source: TopicSource) -> TopicSource:
        self.db.add(source)
        self.db.flush()
        return source


class WorkflowRunRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, workflow_id: uuid.UUID) -> WorkflowRun | None:
        return self.db.get(WorkflowRun, workflow_id)

    def active_for(self, *, workflow_type: str, cycle_id: uuid.UUID | None) -> WorkflowRun | None:
        stmt = select(WorkflowRun).where(
            WorkflowRun.workflow_type == workflow_type,
            WorkflowRun.discovery_cycle_id == cycle_id,
            WorkflowRun.status.in_([WorkflowStatus.PENDING.value, WorkflowStatus.RUNNING.value]),
        )
        return self.db.scalar(stmt)

    def latest_for(self, *, workflow_type: str, cycle_id: uuid.UUID | None) -> WorkflowRun | None:
        return self.db.scalar(
            select(WorkflowRun)
            .where(
                WorkflowRun.workflow_type == workflow_type,
                WorkflowRun.discovery_cycle_id == cycle_id,
            )
            .order_by(WorkflowRun.created_at.desc())
            .limit(1)
        )

    def list(
        self,
        *,
        cycle_id: uuid.UUID | None = None,
        workflow_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[WorkflowRun], int]:
        filters = []
        if cycle_id is not None:
            filters.append(WorkflowRun.discovery_cycle_id == cycle_id)
        if workflow_type is not None:
            filters.append(WorkflowRun.workflow_type == workflow_type)
        total = int(self.db.scalar(select(func.count()).select_from(WorkflowRun).where(*filters)) or 0)
        stmt = select(WorkflowRun).where(*filters).order_by(WorkflowRun.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def add(self, workflow: WorkflowRun) -> WorkflowRun:
        self.db.add(workflow)
        self.db.flush()
        return workflow

    # ------------------------------------------------------------------ worker

    def claim_next(self, *, worker_id: str) -> WorkflowRun | None:
        """Atomically claim the oldest pending run.

        ``FOR UPDATE SKIP LOCKED`` lets several workers poll the same table
        without ever handing the same row to two of them. The lock is released
        by the commit below, so the actual executor never holds a row lock for
        the duration of the job.
        """

        row = self.db.execute(
            text(
                "SELECT id FROM workflow_runs "
                "WHERE status = :pending "
                "ORDER BY created_at "
                "FOR UPDATE SKIP LOCKED "
                "LIMIT 1"
            ),
            {"pending": WorkflowStatus.PENDING.value},
        ).first()
        if row is None:
            self.db.rollback()
            return None

        workflow = self.db.get(WorkflowRun, row[0])
        if workflow is None:
            self.db.rollback()
            return None

        now = datetime.now(UTC)
        workflow.status = WorkflowStatus.RUNNING.value
        workflow.claimed_by = worker_id
        workflow.claimed_at = now
        workflow.heartbeat_at = now
        workflow.started_at = workflow.started_at or now
        workflow.attempts = (workflow.attempts or 0) + 1
        self.db.commit()
        return workflow

    def heartbeat(self, workflow_id: uuid.UUID, *, worker_id: str) -> bool:
        """Refresh the lease for a run this worker still owns."""

        result = self.db.execute(
            update(WorkflowRun)
            .where(
                WorkflowRun.id == workflow_id,
                WorkflowRun.status == WorkflowStatus.RUNNING.value,
                WorkflowRun.claimed_by == worker_id,
            )
            .values(heartbeat_at=datetime.now(UTC))
        )
        self.db.commit()
        return bool(result.rowcount)

    def release(self, workflow_id: uuid.UUID, *, worker_id: str, reason: str) -> None:
        """Return a claimed run to the queue after a graceful worker stop."""

        workflow = self.db.get(WorkflowRun, workflow_id)
        if workflow is None:
            return
        if workflow.status == WorkflowStatus.RUNNING.value and workflow.claimed_by == worker_id:
            workflow.status = WorkflowStatus.PENDING.value
            workflow.claimed_by = None
            workflow.claimed_at = None
            workflow.heartbeat_at = None
            workflow.extra_metadata = {
                **(workflow.extra_metadata or {}),
                "worker_released": reason,
            }
        self.db.commit()

    def recover_stale(self, *, lease_seconds: int, max_attempts: int) -> dict[str, int]:
        """Requeue (or fail) runs abandoned by a dead worker.

        A run is abandoned when its ``heartbeat_at`` is older than the lease.
        Requeueing is bounded by ``max_attempts`` so a job that crashes the
        worker on every attempt eventually surfaces as failed instead of
        looping forever.
        """

        cutoff = datetime.now(UTC) - timedelta(seconds=lease_seconds)
        stale = list(
            self.db.scalars(
                select(WorkflowRun).where(
                    WorkflowRun.status == WorkflowStatus.RUNNING.value,
                    WorkflowRun.claimed_by.is_not(None),
                    or_(WorkflowRun.heartbeat_at.is_(None), WorkflowRun.heartbeat_at < cutoff),
                )
            )
        )
        requeued = 0
        failed = 0
        for workflow in stale:
            if (workflow.attempts or 0) < max_attempts:
                workflow.status = WorkflowStatus.PENDING.value
                workflow.claimed_by = None
                workflow.claimed_at = None
                workflow.heartbeat_at = None
                workflow.error_message = "Worker lease expired; the run was requeued."
                requeued += 1
            else:
                workflow.status = WorkflowStatus.FAILED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = f"Worker lease expired after {workflow.attempts} attempt(s); giving up."
                failed += 1
        if requeued or failed:
            self.db.commit()
        return {"requeued": requeued, "failed": failed}

    def queue_stats(self) -> dict[str, int]:
        rows = self.db.execute(
            select(WorkflowRun.status, func.count(WorkflowRun.id)).group_by(WorkflowRun.status)
        ).all()
        stats = {status: int(count) for status, count in rows}
        return {
            "pending": stats.get(WorkflowStatus.PENDING.value, 0),
            "running": stats.get(WorkflowStatus.RUNNING.value, 0),
            "failed": stats.get(WorkflowStatus.FAILED.value, 0),
            "completed": stats.get(WorkflowStatus.COMPLETED.value, 0),
            "partial": stats.get(WorkflowStatus.PARTIAL.value, 0),
            "cancelled": stats.get(WorkflowStatus.CANCELLED.value, 0),
        }
