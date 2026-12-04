"""Discovery cycle, topic and topic source entities."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.catalog import Category, Keyword
from app.models.enums import (
    DiscoveryCycleStatus,
    LongFormSuitability,
    TopicStatus,
)


class DiscoveryCycle(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "discovery_cycles"

    status: Mapped[str] = mapped_column(String(32), default=DiscoveryCycleStatus.PENDING.value, nullable=False)
    # Human-readable identity for the workspace. Both are optional: old cycles
    # (and cycles created from the API) keep working without a name.
    name: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    # Workspace ownership. A cycle with an owner belongs to exactly one
    # category (the AI or academic workspace); scoped managers only see and
    # mutate cycles inside their category. NULL is the legacy shared cycle and
    # stays visible so existing data is not orphaned.
    workspace_category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    created_by: Mapped[str | None] = mapped_column(String(255))
    # Kept for backwards compatibility and the legacy API fields; the
    # authoritative per-category map for new cycles is ``category_targets``.
    target_ai_count: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    target_academic_count: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    category_targets: Mapped[dict[str, int]] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    extra_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    topics: Mapped[list[Topic]] = relationship(back_populates="discovery_cycle", cascade="all, delete-orphan")
    workspace_category: Mapped[Category | None] = relationship(foreign_keys=[workspace_category_id])

    @property
    def total_target(self) -> int:
        if self.category_targets:
            return sum(int(value) for value in self.category_targets.values())
        return self.target_ai_count + self.target_academic_count


class Topic(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "topics"
    __table_args__ = (
        UniqueConstraint(
            "discovery_cycle_id",
            "category_id",
            "normalized_title",
            name="uq_topics_cycle_category_normalized_title",
        ),
        Index("ix_topics_cycle_category_status", "discovery_cycle_id", "category_id", "status"),
    )

    discovery_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("discovery_cycles.id", ondelete="CASCADE"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    normalized_title: Mapped[str] = mapped_column(String(512), nullable=False)
    original_keyword_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("keywords.id", ondelete="SET NULL")
    )
    description: Mapped[str | None] = mapped_column(Text)
    source_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    scores: Mapped[dict[str, float]] = mapped_column(JSONB, default=dict, nullable=False)
    overall_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Explicit human channel choice from the unified topic workspace. NULL is
    # the legacy behaviour: Telegram plus the submitted Reels/Long-form
    # selections. A list (e.g. ``["telegram"]``) is authoritative for planning.
    selected_channels: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    recommendation_reason: Mapped[str | None] = mapped_column(Text)
    content_angle: Mapped[str | None] = mapped_column(Text)
    long_form_suitability: Mapped[str] = mapped_column(
        String(16), default=LongFormSuitability.MEDIUM.value, nullable=False
    )
    long_form_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=TopicStatus.DISCOVERED.value, nullable=False)
    # Set by the topic clustering engine; nullable until clustering runs.
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topic_clusters.id", ondelete="SET NULL"), index=True
    )

    discovery_cycle: Mapped[DiscoveryCycle] = relationship(back_populates="topics")
    category: Mapped[Category] = relationship()
    original_keyword: Mapped[Keyword | None] = relationship()
    sources: Mapped[list[TopicSource]] = relationship(back_populates="topic", cascade="all, delete-orphan")


class TopicSource(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "topic_sources"
    __table_args__ = (UniqueConstraint("topic_id", "url", name="uq_topic_sources_topic_url"),)

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    # Nullable so a source that predates the registry (or has no stable URL)
    # still persists; every new row links back to ``input_sources``.
    input_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("input_sources.id", ondelete="SET NULL"), index=True
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    snippet: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    source_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    topic: Mapped[Topic] = relationship(back_populates="sources")
