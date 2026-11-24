"""Catalog entities: categories, keywords and courses."""

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Category(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "categories"

    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Reuse the AI or academic editorial profile (writers, scoring, quality)
    # while keeping the category itself fully user-defined.
    content_profile: Mapped[str] = mapped_column(
        String(32), default="academic", server_default="academic", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    keywords: Mapped[list[Keyword]] = relationship(back_populates="category", cascade="all, delete-orphan")


class Keyword(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "keywords"
    __table_args__ = (
        UniqueConstraint(
            "category_id",
            "keyword",
            "language",
            "target_source",
            name="uq_keywords_category_keyword_language_source",
        ),
        Index("ix_keywords_category_active", "category_id", "is_active"),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    keyword: Mapped[str] = mapped_column(String(255), nullable=False)
    language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    target_source: Mapped[str] = mapped_column(String(32), default="duckduckgo", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    category: Mapped[Category] = relationship(back_populates="keywords")


class Course(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("department", "title", "course_type", name="uq_courses_department_title_type"),
        Index("ix_courses_department_active", "department", "is_active"),
    )

    department: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Never invent URLs: this stays NULL until a real URL is provided.
    url: Mapped[str | None] = mapped_column(String(2048))
    course_type: Mapped[str] = mapped_column(String(32), default="lesson", nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL")
    )
    related_keywords: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


__all__ = ["Category", "Course", "Keyword"]
