"""Blog articles: the public editorial layer on top of approved blog content.

An article is always derived from a real, approved ``ContentItem`` (channel
``blog``). The editorial lifecycle is explicit:

    DRAFT → IN_REVIEW → APPROVED → SCHEDULED → PUBLISHED

Only ``PUBLISHED`` articles are ever visible through the public endpoints.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class BlogArticle(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "blog_articles"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_blog_articles_slug"),
        UniqueConstraint("content_item_id", name="uq_blog_articles_content_item"),
        Index("ix_blog_articles_status_published", "status", "published_at"),
        Index("ix_blog_articles_category_status", "category_id", "status"),
    )

    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    excerpt: Mapped[str | None] = mapped_column(String(500))
    body_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    body_html: Mapped[str] = mapped_column(Text, nullable=False)
    meta_description: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    cover_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("image_assets.id", ondelete="SET NULL")
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[str | None] = mapped_column(String(255))

    content_item = relationship("ContentItem")
    topic = relationship("Topic")
    category = relationship("Category")
    cover_asset = relationship("ImageAsset")


__all__ = ["BlogArticle"]
