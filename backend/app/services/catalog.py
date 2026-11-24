"""Catalog application services."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.models.catalog import Category, Course, Keyword
from app.repositories.catalog import CategoryRepository, CourseRepository, KeywordRepository
from app.schemas.catalog import (
    CategoryCreate,
    CategoryUpdate,
    CourseCreate,
    CourseUpdate,
    KeywordCreate,
    KeywordUpdate,
)


class CategoryService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = CategoryRepository(db)

    def list(self, *, active_only: bool = False) -> list[Category]:
        return self.repo.list(active_only=active_only)

    def get(self, category_id: uuid.UUID) -> Category:
        category = self.repo.get(category_id)
        if category is None:
            raise NotFoundError("Category not found")
        return category

    def create(self, payload: CategoryCreate) -> Category:
        if self.repo.get_by_slug(payload.slug) or self.repo.get_by_name(payload.name):
            raise ConflictError("A category with this name or slug already exists")
        category = Category(
            name=payload.name.strip(),
            slug=payload.slug.strip(),
            description=payload.description,
            content_profile=payload.content_profile,
            is_active=payload.is_active,
        )
        self.repo.add(category)
        self.db.commit()
        return category

    def update(self, category_id: uuid.UUID, payload: CategoryUpdate) -> Category:
        category = self.get(category_id)
        if payload.name is not None:
            existing = self.repo.get_by_name(payload.name.strip())
            if existing is not None and existing.id != category.id:
                raise ConflictError("A category with this name already exists")
            category.name = payload.name.strip()
        if payload.description is not None:
            category.description = payload.description
        if payload.content_profile is not None:
            category.content_profile = payload.content_profile
        if payload.is_active is not None:
            category.is_active = payload.is_active
        self.db.commit()
        return category


class KeywordService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = KeywordRepository(db)
        self.categories = CategoryRepository(db)

    def list(
        self,
        *,
        category_id: uuid.UUID | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Keyword], int]:
        return self.repo.list(
            category_id=category_id,
            is_active=is_active,
            search=search,
            limit=limit,
            offset=offset,
        )

    def list_scoped(
        self,
        category_ids: Sequence[uuid.UUID],
        *,
        category_id: uuid.UUID | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Keyword], int]:
        """List keywords restricted to a set of category ids (RBAC scope)."""
        return self.repo.list(
            category_id=category_id,
            category_ids=list(category_ids),
            is_active=is_active,
            search=search,
            limit=limit,
            offset=offset,
        )

    def get(self, keyword_id: uuid.UUID) -> Keyword:
        keyword = self.repo.get(keyword_id)
        if keyword is None:
            raise NotFoundError("Keyword not found")
        return keyword

    def create(self, payload: KeywordCreate) -> Keyword:
        if self.categories.get(payload.category_id) is None:
            raise BusinessRuleError("Category does not exist")
        if self.repo.find(
            category_id=payload.category_id,
            keyword=payload.keyword,
            language=payload.language,
            target_source=payload.target_source,
        ):
            raise ConflictError("This keyword already exists for the category and source")
        keyword = Keyword(
            category_id=payload.category_id,
            keyword=payload.keyword,
            language=payload.language,
            target_source=payload.target_source,
            is_active=payload.is_active,
        )
        self.repo.add(keyword)
        self.db.commit()
        return keyword

    def update(self, keyword_id: uuid.UUID, payload: KeywordUpdate) -> Keyword:
        keyword = self.get(keyword_id)
        new_keyword = (payload.keyword or keyword.keyword).strip()
        new_language = payload.language or keyword.language
        new_source = payload.target_source or keyword.target_source
        duplicate = self.repo.find(
            category_id=keyword.category_id,
            keyword=new_keyword,
            language=new_language,
            target_source=new_source,
        )
        if duplicate is not None and duplicate.id != keyword.id:
            raise ConflictError("This keyword already exists for the category and source")

        keyword.keyword = new_keyword
        keyword.language = new_language
        keyword.target_source = new_source
        if payload.is_active is not None:
            keyword.is_active = payload.is_active
        self.db.commit()
        return keyword


class CourseService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = CourseRepository(db)
        self.categories = CategoryRepository(db)

    def list(
        self,
        *,
        department: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[list[Course], int]:
        return self.repo.list(
            department=department,
            is_active=is_active,
            search=search,
            limit=limit,
            offset=offset,
        )

    def get(self, course_id: uuid.UUID) -> Course:
        course = self.repo.get(course_id)
        if course is None:
            raise NotFoundError("Course not found")
        return course

    def create(self, payload: CourseCreate) -> Course:
        if payload.category_id and self.categories.get(payload.category_id) is None:
            raise BusinessRuleError("Category does not exist")
        if self.repo.find(
            department=payload.department,
            title=payload.title,
            course_type=payload.course_type,
        ):
            raise ConflictError("This course already exists for the department and type")
        course = Course(
            department=payload.department.strip(),
            title=payload.title.strip(),
            description=payload.description,
            url=payload.url,
            course_type=payload.course_type,
            category_id=payload.category_id,
            related_keywords=payload.related_keywords,
            is_active=payload.is_active,
        )
        self.repo.add(course)
        self.db.commit()
        return course

    def update(self, course_id: uuid.UUID, payload: CourseUpdate) -> Course:
        course = self.get(course_id)
        if payload.category_id and self.categories.get(payload.category_id) is None:
            raise BusinessRuleError("Category does not exist")
        for field in ("department", "title", "description", "url", "course_type"):
            value = getattr(payload, field)
            if value is not None:
                setattr(course, field, value.strip() if isinstance(value, str) else value)
        if payload.category_id is not None:
            course.category_id = payload.category_id
        if payload.related_keywords is not None:
            course.related_keywords = payload.related_keywords
        if payload.is_active is not None:
            course.is_active = payload.is_active
        self.db.commit()
        return course
