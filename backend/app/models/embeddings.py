"""Vectorized published content used for duplicate detection.

The table is backed by the pgvector extension: ``embedding`` is a
``vector(EMBEDDING_DIMENSIONS)`` column queried with cosine distance. The
dimension is fixed at 1536 (OpenAI ``text-embedding-3-small``) and the local
hashing fallback produces vectors of the same size, so both providers are
interchangeable.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

EMBEDDING_DIMENSIONS = 1536


class PublishedContent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One published piece of content, vectorized for later comparisons."""

    __tablename__ = "published_content"
    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_published_content_content_hash"),
        Index("ix_published_content_category_channel", "category_slug", "channel"),
    )

    category_slug: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    angle: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    link: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(String(64))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=False)
    extra_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict, nullable=False)


__all__ = ["EMBEDDING_DIMENSIONS", "PublishedContent"]
