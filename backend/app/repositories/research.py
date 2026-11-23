"""Persistence for research runs, sources and briefs."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.discovery import Topic
from app.models.research import ResearchBrief, ResearchRun, ResearchSource


class ResearchRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_run(self, run_id: uuid.UUID) -> ResearchRun | None:
        return self.db.get(ResearchRun, run_id)

    def latest_run_for_topic(self, topic_id: uuid.UUID) -> ResearchRun | None:
        return self.db.scalar(
            select(ResearchRun).where(ResearchRun.topic_id == topic_id).order_by(ResearchRun.created_at.desc()).limit(1)
        )

    def list_runs_for_topic(self, topic_id: uuid.UUID) -> list[ResearchRun]:
        return list(
            self.db.scalars(
                select(ResearchRun).where(ResearchRun.topic_id == topic_id).order_by(ResearchRun.created_at.desc())
            )
        )

    def latest_brief_for_topic(self, topic_id: uuid.UUID) -> ResearchBrief | None:
        return self.db.scalar(
            select(ResearchBrief)
            .where(ResearchBrief.topic_id == topic_id)
            .order_by(ResearchBrief.version.desc())
            .limit(1)
        )

    def get_brief(self, brief_id: uuid.UUID) -> ResearchBrief | None:
        return self.db.get(ResearchBrief, brief_id)

    def get_brief_by_version(self, topic_id: uuid.UUID, version: int) -> ResearchBrief | None:
        return self.db.scalar(
            select(ResearchBrief).where(ResearchBrief.topic_id == topic_id, ResearchBrief.version == version)
        )

    def max_brief_version(self, topic_id: uuid.UUID) -> int:
        return int(
            self.db.scalar(select(func.max(ResearchBrief.version)).where(ResearchBrief.topic_id == topic_id)) or 0
        )

    def list_sources(self, run_id: uuid.UUID) -> list[ResearchSource]:
        return list(
            self.db.scalars(
                select(ResearchSource)
                .where(ResearchSource.research_run_id == run_id)
                .order_by(ResearchSource.created_at)
            )
        )

    def get_source(self, source_id: uuid.UUID) -> ResearchSource | None:
        return self.db.get(ResearchSource, source_id)

    def find_source(self, run_id: uuid.UUID, url: str) -> ResearchSource | None:
        return self.db.scalar(
            select(ResearchSource).where(ResearchSource.research_run_id == run_id, ResearchSource.url == url)
        )

    def add_run(self, run: ResearchRun) -> ResearchRun:
        self.db.add(run)
        self.db.flush()
        return run

    def add_source(self, source: ResearchSource) -> ResearchSource:
        self.db.add(source)
        self.db.flush()
        return source

    def add_brief(self, brief: ResearchBrief) -> ResearchBrief:
        self.db.add(brief)
        self.db.flush()
        return brief

    def briefs_for_cycle(
        self,
        cycle_id: uuid.UUID,
        *,
        category_ids: list[uuid.UUID] | None = None,
    ) -> list[ResearchBrief]:
        filters = [Topic.discovery_cycle_id == cycle_id]
        if category_ids is not None:
            filters.append(Topic.category_id.in_(category_ids))
        return list(
            self.db.scalars(
                select(ResearchBrief)
                .join(Topic, Topic.id == ResearchBrief.topic_id)
                .where(*filters)
                .options(selectinload(ResearchBrief.topic))
                .order_by(ResearchBrief.created_at.desc())
            )
        )
