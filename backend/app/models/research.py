"""Research runs, sources and reusable research briefs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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
from app.models.discovery import Topic
from app.models.enums import ExtractionStatus, ResearchRunStatus


class ResearchRun(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "research_runs"
    __table_args__ = (Index("ix_research_runs_topic_status", "topic_id", "status"),)

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default=ResearchRunStatus.PENDING.value, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    extra_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    topic: Mapped[Topic] = relationship()
    sources: Mapped[list[ResearchSource]] = relationship(back_populates="research_run", cascade="all, delete-orphan")


class ResearchSource(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "research_sources"
    __table_args__ = (UniqueConstraint("research_run_id", "url", name="uq_research_sources_run_url"),)

    research_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("research_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Registry provenance; nullable for runs that predate the registry.
    input_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("input_sources.id", ondelete="SET NULL"), index=True
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    snippet: Mapped[str | None] = mapped_column(Text)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    extraction_status: Mapped[str] = mapped_column(String(32), default=ExtractionStatus.PENDING.value, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    source_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    research_run: Mapped[ResearchRun] = relationship(back_populates="sources")


class ResearchBrief(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "research_briefs"
    __table_args__ = (
        UniqueConstraint("topic_id", "version", name="uq_research_briefs_topic_version"),
        Index("ix_research_briefs_topic_current", "topic_id", "version"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    research_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_runs.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    why_matters: Mapped[str | None] = mapped_column(Text)
    key_facts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    claims: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    examples: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    statistics: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    audience_questions: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    content_angle: Mapped[str | None] = mapped_column(Text)
    course_reference: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    structured_data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    # Phase 1: a brief that cannot reach the configured independent-source
    # target is persisted as needs_review instead of being silently accepted.
    validation_status: Mapped[str] = mapped_column(String(32), default="unvalidated", nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)

    topic: Mapped[Topic] = relationship()
    research_run: Mapped[ResearchRun] = relationship()
