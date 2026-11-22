"""Persistence helpers for topic clusters, audit events and governance data."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.discovery import Topic
from app.models.intelligence import AuditEvent, ContentPlan, TopicCluster


class TopicClusterRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, cluster_id: uuid.UUID) -> TopicCluster | None:
        return self.db.get(TopicCluster, cluster_id)

    def list_for_cycle(
        self,
        cycle_id: uuid.UUID,
        *,
        category_id: uuid.UUID | None = None,
        status: str | None = None,
        min_score: float | None = None,
        search: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[list[TopicCluster], int]:
        filters = [TopicCluster.discovery_cycle_id == cycle_id]
        if category_id is not None:
            filters.append(TopicCluster.category_id == category_id)
        if status is not None:
            filters.append(TopicCluster.status == status)
        if min_score is not None:
            filters.append(TopicCluster.opportunity_score >= min_score)
        if search:
            filters.append(TopicCluster.title.ilike(f"%{search.strip()}%"))
        total = int(self.db.scalar(select(func.count()).select_from(TopicCluster).where(*filters)) or 0)
        stmt = (
            select(TopicCluster)
            .where(*filters)
            .order_by(TopicCluster.opportunity_score.desc(), TopicCluster.title)
            .limit(limit)
            .offset(offset)
        )
        return list(self.db.scalars(stmt)), total

    def list_members(self, cluster_ids: Sequence[uuid.UUID]) -> list[Topic]:
        if not cluster_ids:
            return []
        return list(
            self.db.scalars(
                select(Topic)
                .where(Topic.cluster_id.in_(list(cluster_ids)))
                .options(
                    selectinload(Topic.sources), selectinload(Topic.category), selectinload(Topic.original_keyword)
                )
                .order_by(Topic.overall_score.desc())
            )
        )

    def delete_for_cycle(self, cycle_id: uuid.UUID) -> int:
        """Remove active clusters so a rebuild starts from a clean slate.

        Topics are detached first because their FK is ``SET NULL``; members are
        reassigned immediately by the rebuild.
        """
        clusters = list(
            self.db.scalars(select(TopicCluster).where(TopicCluster.discovery_cycle_id == cycle_id))
        )
        for cluster in clusters:
            self.db.delete(cluster)
        return len(clusters)

    def add(self, cluster: TopicCluster) -> TopicCluster:
        self.db.add(cluster)
        self.db.flush()
        return cluster


class ContentPlanRepository:
    """Upsert-style store for the persisted, inspectable generation plan."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_for_cycle(self, cycle_id: uuid.UUID) -> ContentPlan | None:
        return self.db.scalar(select(ContentPlan).where(ContentPlan.discovery_cycle_id == cycle_id))

    def upsert(self, cycle_id: uuid.UUID, plan: dict[str, Any], *, created_by: str | None = None) -> ContentPlan:
        existing = self.get_for_cycle(cycle_id)
        if existing is None:
            row = ContentPlan(discovery_cycle_id=cycle_id, plan=plan, created_by=created_by)
            self.db.add(row)
            self.db.flush()
            return row
        existing.plan = plan
        existing.created_by = created_by or existing.created_by
        self.db.flush()
        return existing


class AuditRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(
        self,
        *,
        event_type: str,
        entity_type: str,
        entity_id: uuid.UUID | None,
        actor: str,
        details: dict | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            actor=actor or "system",
            details=details or {},
        )
        self.db.add(event)
        self.db.flush()
        return event

    def list_for_entity(self, entity_type: str, entity_id: uuid.UUID, *, limit: int = 100) -> list[AuditEvent]:
        return list(
            self.db.scalars(
                select(AuditEvent)
                .where(AuditEvent.entity_type == entity_type, AuditEvent.entity_id == entity_id)
                .order_by(AuditEvent.created_at.desc())
                .limit(limit)
            )
        )


__all__ = ["AuditRepository", "ContentPlanRepository", "TopicClusterRepository"]
