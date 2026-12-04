"""Phase 1 intelligence, governance and visual-production entities.

These tables extend the original weekly-cycle schema with:

* ``topic_clusters`` — content opportunities formed by grouping related topics
  so a human can approve an *opportunity* rather than an isolated search hit.
* ``audit_events`` — append-only record of human and automated decisions.
* ``users`` — authentication principals with a role used for RBAC.
* ``visual_briefs`` / ``image_assets`` — the human-controlled image workflow.
* ``image_provider_configs`` / ``image_guidelines`` — configurable, admin-owned
  visual rules and provider settings.
* ``content_plans`` / ``content_revisions`` — inspectable plans and bounded
  revision history for generated content.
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    ClusterStatus,
    ImageAssetSource,
    PublicationStatus,
    VisualBriefStatus,
)


class TopicCluster(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A group of related topics that together form one content opportunity.

    ``score_breakdown`` holds every signal used to compute ``opportunity_score``
    so the number is always explainable to a reviewer.
    """

    __tablename__ = "topic_clusters"
    __table_args__ = (
        UniqueConstraint(
            "discovery_cycle_id",
            "category_id",
            "normalized_title",
            name="uq_topic_clusters_cycle_category_normalized_title",
        ),
        Index("ix_topic_clusters_cycle_score", "discovery_cycle_id", "opportunity_score"),
        Index("ix_topic_clusters_cycle_status", "discovery_cycle_id", "status"),
    )

    discovery_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_cycles.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    normalized_title: Mapped[str] = mapped_column(String(512), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    member_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    opportunity_score: Mapped[float] = mapped_column(default=0.0, nullable=False)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=ClusterStatus.ACTIVE.value, nullable=False)
    # Manual merges keep a pointer to the surviving cluster instead of deleting
    # history, so an audit trail always resolves.
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topic_clusters.id", ondelete="SET NULL")
    )


class AuditEvent(Base, UUIDPrimaryKeyMixin):
    """Append-only governance log for approvals, merges, reviews and publishing."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
        Index("ix_audit_events_type_created", "event_type", "created_at"),
    )

    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor: Mapped[str] = mapped_column(String(120), default="system", nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Authentication principal.

    Passwords are stored as PBKDF2-HMAC-SHA256 hashes (``algorithm$iterations$
    salt$hash``); plaintext is never persisted. The role drives RBAC.

    ``must_change_password`` forces a password change at first login for
    seeded/bootstrapped accounts. ``categories`` scopes non-admin users to the
    categories they manage; admins ignore the scope entirely.
    """

    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_email_lower", text("lower(email)"), unique=True),
        Index("ix_users_username_lower", text("lower(username)"), unique=True),
    )

    # Logging in is username-based. Email is optional contact metadata only.
    username: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    category_links: Mapped[list[UserCategory]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def category_ids(self) -> list[uuid.UUID]:
        return [link.category_id for link in self.category_links]


class UserCategory(Base, UUIDPrimaryKeyMixin):
    """Category-scoping link: which categories a user may manage."""

    __tablename__ = "user_categories"
    __table_args__ = (
        UniqueConstraint("user_id", "category_id", name="uq_user_categories_user_category"),
        Index("ix_user_categories_user", "user_id"),
        Index("ix_user_categories_category", "category_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user: Mapped[User] = relationship(back_populates="category_links")


class ImageProviderConfig(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Admin-owned image provider configuration.

    The API key itself is never stored here. ``api_key_env_var`` names the
    environment variable that holds it, so secrets stay in the deployment's
    secret store and cannot leak through a database dump or an API response.
    """

    __tablename__ = "image_provider_configs"

    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    provider_type: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    api_key_env_var: Mapped[str] = mapped_column(String(120), nullable=False)
    extra_settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Phase 7: the deployment's default provider (exactly one), the model
    # names a Super-Admin can pick from in the UI, and when the connection
    # was last tested. Only these three columns were added; the key still
    # lives exclusively in the named environment variable.
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    models: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ImageGuideline(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Editable visual rule set; at most one active guideline per channel."""

    __tablename__ = "image_guidelines"
    __table_args__ = (Index("ix_image_guidelines_channel_active", "channel", "is_active"),)

    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(120))


class VisualBrief(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Prompt lifecycle for one content item image.

    Status transitions are explicit and must be validated by the service:
    ``draft -> prompt_ready -> prompt_approved -> generated`` (or ``uploaded``),
    then ``selected``. Generation is only allowed from ``prompt_approved``.
    """

    __tablename__ = "visual_briefs"
    __table_args__ = (
        UniqueConstraint("content_item_id", "prompt_version", name="uq_visual_briefs_item_version"),
        Index("ix_visual_briefs_item_status", "content_item_id", "status"),
    )

    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    placement: Mapped[str] = mapped_column(String(64), default="cover", nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), nullable=False)
    style_notes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=VisualBriefStatus.DRAFT.value, nullable=False)
    approved_prompt: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(String(120))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    guideline_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("image_guidelines.id", ondelete="SET NULL")
    )
    # Honest, observable generation state. Providers are synchronous today, so
    # the UI can only ever observe idle/generating/completed/failed — never a
    # fabricated percentage or a progress bar that is not backed by a job.
    generation_status: Mapped[str] = mapped_column(
        String(24), default="idle", server_default="idle", nullable=False
    )
    generation_error: Mapped[str | None] = mapped_column(Text)
    generation_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    assets: Mapped[list[ImageAsset]] = relationship(back_populates="visual_brief", cascade="all, delete-orphan")


class ImageAsset(Base, UUIDPrimaryKeyMixin):
    """A generated or manually uploaded image with provenance."""

    __tablename__ = "image_assets"
    __table_args__ = (
        Index("ix_image_assets_content_item", "content_item_id"),
        Index("ix_image_assets_brief", "visual_brief_id"),
    )

    visual_brief_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("visual_briefs.id", ondelete="CASCADE"), nullable=False
    )
    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(32), default=ImageAssetSource.GENERATED.value, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(255))
    prompt_used: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="ready", nullable=False)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    asset_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    visual_brief: Mapped[VisualBrief] = relationship(back_populates="assets")


class ContentPlan(Base, UUIDPrimaryKeyMixin):
    """Persisted, inspectable plan produced before channel generation."""

    __tablename__ = "content_plans"
    __table_args__ = (UniqueConstraint("discovery_cycle_id", name="uq_content_plans_cycle"),)

    discovery_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_cycles.id", ondelete="CASCADE"), nullable=False
    )
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ContentRevision(Base, UUIDPrimaryKeyMixin):
    """Immutable snapshot of a content item version, including QC outcome."""

    __tablename__ = "content_revisions"
    __table_args__ = (Index("ix_content_revisions_item_version", "content_item_id", "version"),)

    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    structured_output: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    quality_status: Mapped[str | None] = mapped_column(String(16))
    feedback: Mapped[str | None] = mapped_column(Text)
    prompt_name: Mapped[str | None] = mapped_column(String(120))
    prompt_version: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


__all__ = [
    "AuditEvent",
    "ContentPlan",
    "ContentRevision",
    "ImageAsset",
    "ImageGuideline",
    "ImageProviderConfig",
    "PublicationStatus",
    "TopicCluster",
    "User",
    "UserCategory",
    "VisualBrief",
    "VisualBriefStatus",
]
