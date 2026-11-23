"""Persistence for categories, keywords and courses."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import Category, Course, Keyword


class CategoryRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list(
        self,
        *,
        active_only: bool = False,
        category_ids: Sequence[uuid.UUID] | None = None,
    ) -> list[Category]:
        stmt = select(Category).order_by(Category.name)
        if active_only:
            stmt = stmt.where(Category.is_active.is_(True))
        if category_ids is not None:
            stmt = stmt.where(Category.id.in_(list(category_ids)))
        return list(self.db.scalars(stmt))

    def get(self, category_id: uuid.UUID) -> Category | None:
        return self.db.get(Category, category_id)

    def get_by_slug(self, slug: str) -> Category | None:
        return self.db.scalar(select(Category).where(Category.slug == slug))

    def get_by_name(self, name: str) -> Category | None:
        return self.db.scalar(select(Category).where(Category.name == name))

    def add(self, category: Category) -> Category:
        self.db.add(category)
        self.db.flush()
        return category


class KeywordRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list(
        self,
        *,
        category_id: uuid.UUID | None = None,
        category_ids: Sequence[uuid.UUID] | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Keyword], int]:
        filters = []
        if category_id is not None:
            filters.append(Keyword.category_id == category_id)
        if category_ids is not None:
            filters.append(Keyword.category_id.in_(list(category_ids)))
        if is_active is not None:
            filters.append(Keyword.is_active.is_(is_active))
        if search:
            filters.append(Keyword.keyword.ilike(f"%{search.strip()}%"))

        count_stmt = select(func.count()).select_from(Keyword).where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)
        stmt = select(Keyword).where(*filters).order_by(Keyword.created_at, Keyword.keyword).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def list_active(self, *, target_source: str | None = None) -> list[Keyword]:
        stmt = select(Keyword).where(Keyword.is_active.is_(True)).order_by(Keyword.keyword)
        if target_source is not None:
            stmt = stmt.where(Keyword.target_source == target_source)
        return list(self.db.scalars(stmt))

    def list_active_in_category(
        self,
        category_id: uuid.UUID,
        target_sources: Sequence[str] | None = None,
    ) -> list[Keyword]:
        """Return active keywords for one category, filtered in SQL.

        ``target_sources`` narrows to the sources a caller can actually query;
        omitting it returns every active keyword of the category.
        """
        stmt = select(Keyword).where(
            Keyword.category_id == category_id,
            Keyword.is_active.is_(True),
        )
        if target_sources is not None:
            stmt = stmt.where(Keyword.target_source.in_(list(target_sources)))
        stmt = stmt.order_by(Keyword.keyword, Keyword.language)
        return list(self.db.scalars(stmt))

    def get(self, keyword_id: uuid.UUID) -> Keyword | None:
        return self.db.get(Keyword, keyword_id)

    def find(self, *, category_id: uuid.UUID, keyword: str, language: str, target_source: str) -> Keyword | None:
        stmt = select(Keyword).where(
            Keyword.category_id == category_id,
            Keyword.keyword == keyword,
            Keyword.language == language,
            Keyword.target_source == target_source,
        )
        return self.db.scalar(stmt)

    def add(self, keyword: Keyword) -> Keyword:
        self.db.add(keyword)
        self.db.flush()
        return keyword


class CourseRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list(
        self,
        *,
        department: str | None = None,
        category_id: uuid.UUID | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[list[Course], int]:
        filters = []
        if department:
            filters.append(Course.department == department)
        if category_id is not None:
            filters.append(Course.category_id == category_id)
        if is_active is not None:
            filters.append(Course.is_active.is_(is_active))
        if search:
            filters.append(Course.title.ilike(f"%{search.strip()}%"))

        total = int(self.db.scalar(select(func.count()).select_from(Course).where(*filters)) or 0)
        stmt = select(Course).where(*filters).order_by(Course.department, Course.title).limit(limit).offset(offset)
        return list(self.db.scalars(stmt)), total

    def get(self, course_id: uuid.UUID) -> Course | None:
        return self.db.get(Course, course_id)

    def find(self, *, department: str, title: str, course_type: str) -> Course | None:
        stmt = select(Course).where(
            Course.department == department,
            Course.title == title,
            Course.course_type == course_type,
        )
        return self.db.scalar(stmt)

    def add(self, course: Course) -> Course:
        self.db.add(course)
        self.db.flush()
        return course
