"""Telegram publishing: policies, durable jobs, attempts and message records.

Design notes
------------
* ``publishing_policies`` is the per-category × channel configuration. The
  default (no row) is "manual with mandatory final approval": content is queued
  only when a human asks for it, and only after the item is APPROVED.
* ``publishing_jobs`` is the durable outbox. One job per content item × channel
  (unique constraint) makes publishing idempotent: retrying the same request
  returns the existing job instead of sending twice.
* ``publishing_attempts`` records every execution attempt with its error code,
  HTTP status and duration, so failures are explainable.
* ``telegram_messages`` records the concrete Telegram message ids that were
  produced, including follow-up chunks of a long post.
"""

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


class PublishingPolicy(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "publishing_policies"
    __table_args__ = (
        UniqueConstraint("category_id", "channel", name="uq_publishing_policies_category_channel"),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(32), default="telegram", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # When true, approving content automatically queues a publishing job. The
    # final-approval gate itself is never bypassed: only APPROVED items qualify.
    auto_publish: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # ``@username`` or a numeric chat id; falls back to TELEGRAM_CHANNEL_USERNAME.
    target_channel: Mapped[str | None] = mapped_column(String(255))
    updated_by: Mapped[str | None] = mapped_column(String(255))

    category = relationship("Category")


class PublishingJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "publishing_jobs"
    __table_args__ = (
        UniqueConstraint("content_item_id", "channel", name="uq_publishing_jobs_item_channel"),
        UniqueConstraint("idempotency_key", name="uq_publishing_jobs_idempotency_key"),
        Index("ix_publishing_jobs_status_scheduled", "status", "scheduled_at"),
        Index("ix_publishing_jobs_status_next_attempt", "status", "next_attempt_at"),
    )

    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publishing_policies.id", ondelete="SET NULL")
    )
    channel: Mapped[str] = mapped_column(String(32), default="telegram", nullable=False)
    # pending | scheduled | running | sent | failed | cancelled
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    target_channel: Mapped[str | None] = mapped_column(String(255))
    claimed_by: Mapped[str | None] = mapped_column(String(120))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(String(255))
    # How the channel is delivered. Telegram/blog execute through their real
    # APIs (``automatic``); Instagram/YouTube have no send integration here, so
    # an editor explicitly records the human delivery with a reference
    # (``manual``). This keeps every channel honest instead of faking success.
    publication_mode: Mapped[str] = mapped_column(String(16), default="automatic", nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(500))
    published_by: Mapped[str | None] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
    # Step-level progress (e.g. which Telegram chunks were already delivered)
    # so a partial failure never re-sends an earlier chunk on retry.
    progress: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    content_item = relationship("ContentItem")
    attempts_log = relationship(
        "PublishingAttempt",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="PublishingAttempt.attempt_number",
    )
    messages = relationship("TelegramMessage", back_populates="job", cascade="all, delete-orphan")


class PublishingAttempt(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "publishing_attempts"
    __table_args__ = (Index("ix_publishing_attempts_job_attempt", "job_id", "attempt_number"),)

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publishing_jobs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # success | failed
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    job = relationship("PublishingJob", back_populates="attempts_log")


class TelegramMessage(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "telegram_messages"
    __table_args__ = (
        UniqueConstraint("chat_username", "message_id", name="uq_telegram_messages_chat_message"),
        Index("ix_telegram_messages_content_item", "content_item_id"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publishing_jobs.id", ondelete="CASCADE"), nullable=False
    )
    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    chat_username: Mapped[str] = mapped_column(String(255), nullable=False)
    message_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    text_preview: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    job = relationship("PublishingJob", back_populates="messages")


__all__ = ["PublishingAttempt", "PublishingJob", "PublishingPolicy", "TelegramMessage"]
