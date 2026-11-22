"""Prompt registry, content packages, content items and quality checks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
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
from app.models.discovery import DiscoveryCycle, Topic
from app.models.enums import ContentItemStatus, ContentPackageStatus
from app.models.research import ResearchBrief


class PromptTemplate(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "prompt_templates"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_prompt_templates_name_version"),
        Index("ix_prompt_templates_channel_category_active", "channel", "category", "is_active"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    channel: Mapped[str | None] = mapped_column(String(32))
    category: Mapped[str | None] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ContentPackage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "content_packages"
    __table_args__ = (UniqueConstraint("topic_id", name="uq_content_packages_topic_id"),)

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    research_brief_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_briefs.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(32), default=ContentPackageStatus.PENDING.value, nullable=False)

    topic: Mapped[Topic] = relationship()
    research_brief: Mapped[ResearchBrief | None] = relationship()
    items: Mapped[list[ContentItem]] = relationship(back_populates="content_package", cascade="all, delete-orphan")


class ContentItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "content_items"
    __table_args__ = (
        UniqueConstraint("content_package_id", "channel", name="uq_content_items_package_channel"),
        Index("ix_content_items_cycle_channel_status", "discovery_cycle_id", "channel", "status"),
        Index("ix_content_items_topic_channel", "topic_id", "channel"),
    )

    content_package_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("content_packages.id", ondelete="CASCADE"),
        nullable=False,
    )
    research_brief_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_briefs.id", ondelete="SET NULL")
    )
    research_brief_version: Mapped[int | None] = mapped_column(Integer)
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    discovery_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("discovery_cycles.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=ContentItemStatus.PENDING.value, nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    structured_output: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    prompt_name: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False)
    generation_model: Mapped[str | None] = mapped_column(String(120))
    generation_provider: Mapped[str | None] = mapped_column(String(64))
    token_usage: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)

    # Durability/observability and the publishing boundary. ``published`` is
    # only ever set after an external confirmation or an explicit human export
    # acknowledgement; approval alone never marks content published.
    revision_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    publication_status: Mapped[str] = mapped_column(String(32), default="unpublished", nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publication_reference: Mapped[str | None] = mapped_column(String(500))

    content_package: Mapped[ContentPackage] = relationship(back_populates="items")
    research_brief: Mapped[ResearchBrief | None] = relationship()
    topic: Mapped[Topic] = relationship()
    discovery_cycle: Mapped[DiscoveryCycle] = relationship()
    quality_checks: Mapped[list[QualityCheck]] = relationship(
        back_populates="content_item", cascade="all, delete-orphan"
    )


class QualityCheck(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "quality_checks"
    __table_args__ = (Index("ix_quality_checks_item_created", "content_item_id", "created_at"),)

    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    suggested_corrections: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    content_item: Mapped[ContentItem] = relationship(back_populates="quality_checks")
