"""Editorial decisions: topic approvals and channel selections."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin
from app.models.catalog import Category
from app.models.discovery import Topic
from app.models.enums import ApprovalDecision, SelectionType


class TopicApproval(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "topic_approvals"
    __table_args__ = (
        UniqueConstraint("topic_id", name="uq_topic_approvals_topic_id"),
        Index("ix_topic_approvals_decision", "decision"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(32), default=ApprovalDecision.NEEDS_REVIEW.value, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    topic: Mapped[Topic] = relationship()


class ContentSelection(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "content_selections"
    __table_args__ = (
        UniqueConstraint(
            "topic_id",
            "discovery_cycle_id",
            "selection_type",
            name="uq_content_selections_topic_cycle_type",
        ),
        Index(
            "ix_content_selections_cycle_type_submitted",
            "discovery_cycle_id",
            "selection_type",
            "is_submitted",
        ),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    discovery_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("discovery_cycles.id", ondelete="CASCADE"),
        nullable=False,
    )
    selection_type: Mapped[str] = mapped_column(String(32), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    is_submitted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    topic: Mapped[Topic] = relationship()
    category: Mapped[Category] = relationship()

    @property
    def is_reels(self) -> bool:
        return self.selection_type == SelectionType.REELS.value
