"""Input source contract and automated discovery configuration entities."""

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
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.catalog import Category
from app.models.enums import (
    DiscoveryTrigger,
    InputMethod,
    SourceDiscoveryRunStatus,
    SourceProcessingStatus,
    SourceType,
)


class InputSubmission(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A user-initiated batch that groups several input sources.

    One submission can contain any mix of text, web, YouTube and PDF sources.
    Items are persisted independently (each keeps its own processing status and
    retry lifecycle) while the submission provides the batch-level audit trail
    the Manual Input workspace needs. Deleting a submission never deletes the
    sources; the foreign key is ``SET NULL``.
    """

    __tablename__ = "input_submissions"
    __table_args__ = (
        Index("ix_input_submissions_category_created_at", "category_id", desc("created_at")),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    # Optional workspace binding; the batch itself never owns the sources.
    cycle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_cycles.id", ondelete="SET NULL")
    )
    label: Mapped[str | None] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(String(120), nullable=True)

    category: Mapped[Category] = relationship()


class InputSubmissionItem(Base, UUIDPrimaryKeyMixin):
    """Membership row linking one submission to one persisted source.

    A source can legitimately appear in more than one submission (a duplicate
    re-submission), so the relation is explicit instead of a column on the
    source. ``position`` preserves the order the user composed.
    """

    __tablename__ = "input_submission_items"
    __table_args__ = (
        UniqueConstraint("submission_id", "source_id", name="uq_input_submission_items_submission_source"),
        Index("ix_input_submission_items_submission_position", "submission_id", "position"),
    )

    submission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("input_submissions.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("input_sources.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    source: Mapped[InputSource] = relationship()


class InputSource(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One persisted input source, regardless of how it was obtained.

    Manual input and automated discovery both write to this table through the
    shared input contract. Type-specific payloads live in ``raw_metadata`` so
    that the normalized columns keep a single stable shape.
    """

    __tablename__ = "input_sources"
    __table_args__ = (
        # Duplicate detection is enforced by the database. The column stays
        # nullable because a source without a stable identity cannot be deduped.
        Index(
            "uq_input_sources_dedupe_key",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
        Index("ix_input_sources_source_type_created_at", "source_type", desc("created_at")),
        Index("ix_input_sources_input_method_priority", "input_method", "priority"),
        Index("ix_input_sources_category_status", "category_id", "processing_status"),
    )

    source_type: Mapped[str] = mapped_column(String(16), default=SourceType.WEB.value, nullable=False)
    input_method: Mapped[str] = mapped_column(String(16), default=InputMethod.MANUAL.value, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    # The original URL is stored verbatim; only canonical_url is normalized.
    original_url: Mapped[str | None] = mapped_column(String(2048))
    canonical_url: Mapped[str | None] = mapped_column(String(2048))
    title: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(String(255))
    publisher: Mapped[str | None] = mapped_column(String(255))
    language: Mapped[str | None] = mapped_column(String(16))
    thumbnail_url: Mapped[str | None] = mapped_column(String(2048))
    # Publication dates are never guessed: NULL means "not declared by the source".
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    raw_content: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    discovery: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    user_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_status: Mapped[str] = mapped_column(
        String(32), default=SourceProcessingStatus.PENDING.value, nullable=False
    )
    dedupe_key: Mapped[str | None] = mapped_column(String(512))
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    category: Mapped[Category] = relationship()


class SourceCacheEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One normalized extraction per canonical URL, shared across research runs.

    The cache is an optimization, never an authority: a miss or an expired row
    simply re-fetches the page, and reviewers can always see ``fetched_at`` /
    ``expires_at``. Raw HTML and secrets are never stored here — only the
    extracted text the Research Brief consumes.
    """

    __tablename__ = "source_cache_entries"
    __table_args__ = (
        UniqueConstraint("canonical_url", name="uq_source_cache_entries_canonical_url"),
        Index("ix_source_cache_entries_expires_at", "expires_at"),
    )

    canonical_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    extracted_text: Mapped[str | None] = mapped_column(Text)
    http_status: Mapped[int | None] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(32), default="research", nullable=False)
    extraction_method: Mapped[str | None] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)


class CategoryDiscoverySetting(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Per-category automated discovery configuration."""

    __tablename__ = "category_discovery_settings"
    __table_args__ = (UniqueConstraint("category_id", name="uq_category_discovery_settings_category_id"),)

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    languages: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    sources: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    domains: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    schedule_frequency: Mapped[str] = mapped_column(String(16), default="weekly", nullable=False)
    schedule_interval_hours: Mapped[int] = mapped_column(Integer, default=168, nullable=False)
    max_results: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    lookback_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    category: Mapped[Category] = relationship()


class RssFeed(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """RSS/Atom feed registered for one category."""

    __tablename__ = "rss_feeds"
    __table_args__ = (UniqueConstraint("category_id", "feed_url", name="uq_rss_feeds_category_feed_url"),)

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    feed_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    check_interval_minutes: Mapped[int] = mapped_column(Integer, default=1440, nullable=False)
    max_items: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    etag: Mapped[str | None] = mapped_column(String(512))
    last_modified: Mapped[str | None] = mapped_column(String(128))
    last_status: Mapped[str | None] = mapped_column(String(32))
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    category: Mapped[Category] = relationship()


class SourceDiscoveryRun(Base, UUIDPrimaryKeyMixin):
    """Execution record of one automated discovery run."""

    __tablename__ = "source_discovery_runs"
    __table_args__ = (UniqueConstraint("label", name="uq_source_discovery_runs_label"),)

    label: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=SourceDiscoveryRunStatus.PENDING.value, nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), default=DiscoveryTrigger.MANUAL.value, nullable=False)
    category_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    sources_requested: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


__all__ = [
    "CategoryDiscoverySetting",
    "InputSource",
    "InputSubmission",
    "InputSubmissionItem",
    "RssFeed",
    "SourceCacheEntry",
    "SourceDiscoveryRun",
]
