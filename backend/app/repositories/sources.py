"""Persistence for input sources and automated discovery configuration."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.sources import (
    CategoryDiscoverySetting,
    InputSource,
    RssFeed,
    SourceDiscoveryRun,
)


class InputSourceRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, source_id: uuid.UUID) -> InputSource | None:
        return self.db.get(InputSource, source_id)

    def find_by_dedupe_key(self, dedupe_key: str | None) -> InputSource | None:
        if not dedupe_key:
            return None
        return self.db.scalar(select(InputSource).where(InputSource.dedupe_key == dedupe_key))

    def find_by_url(self, url: str | None) -> InputSource | None:
        """Registry lookup by canonical URL first, then the original URL."""
        if not url:
            return None
        return self.db.scalar(
            select(InputSource).where(
                or_(InputSource.canonical_url == url, InputSource.original_url == url)
            )
        )

    def add(self, source: InputSource) -> InputSource:
        self.db.add(source)
        self.db.flush()
        return source

    def list(
        self,
        *,
        source_type: str | None = None,
        input_method: str | None = None,
        category_id: uuid.UUID | None = None,
        category_ids: Sequence[uuid.UUID] | None = None,
        processing_status: str | None = None,
        provider: str | None = None,
        cycle_id: uuid.UUID | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[InputSource], int]:
        filters = []
        if source_type is not None:
            filters.append(InputSource.source_type == source_type)
        if input_method is not None:
            filters.append(InputSource.input_method == input_method)
        if category_id is not None:
            filters.append(InputSource.category_id == category_id)
        if category_ids is not None:
            filters.append(InputSource.category_id.in_(list(category_ids)))
        if processing_status is not None:
            filters.append(InputSource.processing_status == processing_status)
        if provider is not None:
            filters.append(
                or_(
                    InputSource.publisher == provider,
                    InputSource.raw_metadata["provider"].astext == provider,
                )
            )
        if cycle_id is not None:
            filters.append(InputSource.discovery["cycle_id"].astext == str(cycle_id))
        if search:
            filters.append(InputSource.title.ilike(f"%{search.strip()}%"))

        total = int(self.db.scalar(select(func.count()).select_from(InputSource).where(*filters)) or 0)
        stmt = select(InputSource).where(*filters).order_by(InputSource.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def list_for_cycle(
        self,
        cycle_id: uuid.UUID,
        *,
        category_id: uuid.UUID | None = None,
        category_ids: list[uuid.UUID] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[InputSource], int]:
        """Sources explicitly attached to a cycle (manual or via a tool)."""
        condition = InputSource.discovery["cycle_id"].astext == str(cycle_id)
        filters = [condition]
        if category_id is not None:
            filters.append(InputSource.category_id == category_id)
        if category_ids is not None:
            filters.append(InputSource.category_id.in_(category_ids))
        total = int(self.db.scalar(select(func.count()).select_from(InputSource).where(*filters)) or 0)
        stmt = (
            select(InputSource)
            .where(*filters)
            .order_by(InputSource.priority.asc(), InputSource.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.db.scalars(stmt)), total

    def list_pending_for_category(
        self,
        category_id: uuid.UUID,
        *,
        limit: int = 100,
    ) -> list[InputSource]:
        """Pending sources for one category, manual (priority 1) first."""
        stmt = (
            select(InputSource)
            .where(InputSource.category_id == category_id)
            .where(InputSource.processing_status == "pending")
            .order_by(InputSource.priority.asc(), InputSource.created_at.asc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt))

    def list_by_run_label(
        self,
        label: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[InputSource], int]:
        """Return sources whose discovery payload references a run label."""
        condition = InputSource.discovery["discovery_run_id"].astext == label
        total = int(self.db.scalar(select(func.count()).select_from(InputSource).where(condition)) or 0)
        stmt = select(InputSource).where(condition).order_by(InputSource.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def stats(self) -> dict[str, object]:
        """Aggregate dashboard counters without loading source rows."""
        total = int(self.db.scalar(select(func.count()).select_from(InputSource)) or 0)
        manual = int(
            self.db.scalar(select(func.count()).select_from(InputSource).where(InputSource.input_method == "manual"))
            or 0
        )
        automated = int(
            self.db.scalar(select(func.count()).select_from(InputSource).where(InputSource.input_method == "automated"))
            or 0
        )
        failed = int(
            self.db.scalar(
                select(func.count()).select_from(InputSource).where(InputSource.processing_status == "failed")
            )
            or 0
        )

        by_type = {
            str(source_type): int(count)
            for source_type, count in self.db.execute(
                select(InputSource.source_type, func.count()).group_by(InputSource.source_type)
            )
        }
        by_status = {
            str(status): int(count)
            for status, count in self.db.execute(
                select(InputSource.processing_status, func.count()).group_by(InputSource.processing_status)
            )
        }
        return {
            "total": total,
            "manual": manual,
            "automated": automated,
            "by_type": by_type,
            "by_status": by_status,
            "failed": failed,
        }


class DiscoverySettingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_category(self, category_id: uuid.UUID) -> CategoryDiscoverySetting | None:
        return self.db.scalar(
            select(CategoryDiscoverySetting).where(CategoryDiscoverySetting.category_id == category_id)
        )

    def list_all(self) -> list[CategoryDiscoverySetting]:
        return list(self.db.scalars(select(CategoryDiscoverySetting).order_by(CategoryDiscoverySetting.created_at)))

    def add(self, setting: CategoryDiscoverySetting) -> CategoryDiscoverySetting:
        self.db.add(setting)
        self.db.flush()
        return setting


class RssFeedRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, feed_id: uuid.UUID) -> RssFeed | None:
        return self.db.get(RssFeed, feed_id)

    def list(
        self,
        *,
        category_id: uuid.UUID | None = None,
        category_ids: Sequence[uuid.UUID] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[RssFeed], int]:
        filters = []
        if category_id is not None:
            filters.append(RssFeed.category_id == category_id)
        if category_ids is not None:
            filters.append(RssFeed.category_id.in_(list(category_ids)))

        total = int(self.db.scalar(select(func.count()).select_from(RssFeed).where(*filters)) or 0)
        stmt = select(RssFeed).where(*filters).order_by(RssFeed.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def find(self, *, category_id: uuid.UUID, feed_url: str) -> RssFeed | None:
        return self.db.scalar(select(RssFeed).where(RssFeed.category_id == category_id, RssFeed.feed_url == feed_url))

    def add(self, feed: RssFeed) -> RssFeed:
        self.db.add(feed)
        self.db.flush()
        return feed

    def delete(self, feed: RssFeed) -> None:
        self.db.delete(feed)
        self.db.flush()


class SourceDiscoveryRunRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, run_id: uuid.UUID) -> SourceDiscoveryRun | None:
        return self.db.get(SourceDiscoveryRun, run_id)

    def list(self, *, limit: int = 20, offset: int = 0) -> tuple[list[SourceDiscoveryRun], int]:
        total = int(self.db.scalar(select(func.count()).select_from(SourceDiscoveryRun)) or 0)
        stmt = select(SourceDiscoveryRun).order_by(SourceDiscoveryRun.created_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def add(self, run: SourceDiscoveryRun) -> SourceDiscoveryRun:
        self.db.add(run)
        self.db.flush()
        return run

    def active_for_category(
        self,
        category_id: uuid.UUID,
        *,
        newer_than: datetime | None = None,
    ) -> SourceDiscoveryRun | None:
        """Return a pending/running run that requested this category.

        ``newer_than`` bounds how old a run may be and still count as active, so
        runs orphaned by a crash cannot suppress scheduling forever.
        """
        filters = [
            SourceDiscoveryRun.category_ids.contains([str(category_id)]),
            SourceDiscoveryRun.status.in_(["pending", "running"]),
        ]
        if newer_than is not None:
            filters.append(SourceDiscoveryRun.created_at >= newer_than)
        return self.db.scalar(
            select(SourceDiscoveryRun).where(*filters).order_by(SourceDiscoveryRun.created_at.desc()).limit(1)
        )

    def latest_label_for_year(self, year: int) -> str | None:
        """Return the highest ``run_{year}_{sequence}`` label, if any."""
        prefix = f"run_{year}_"
        return self.db.scalar(
            select(SourceDiscoveryRun.label)
            .where(SourceDiscoveryRun.label.like(f"{prefix}%"))
            .order_by(SourceDiscoveryRun.label.desc())
            .limit(1)
        )


__all__ = [
    "DiscoverySettingRepository",
    "InputSourceRepository",
    "RssFeedRepository",
    "SourceDiscoveryRunRepository",
]
