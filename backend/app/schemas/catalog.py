"""Category, keyword and course API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str | None = None
    content_profile: Literal["ai", "academic"] = "academic"
    is_active: bool = True


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    content_profile: Literal["ai", "academic"] | None = None
    is_active: bool | None = None


class CategoryRead(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    content_profile: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class KeywordCreate(BaseModel):
    category_id: uuid.UUID
    keyword: str = Field(min_length=1, max_length=255)
    language: str = Field(default="en", min_length=2, max_length=10)
    target_source: str = Field(default="duckduckgo", min_length=2, max_length=32)
    is_active: bool = True

    @field_validator("keyword")
    @classmethod
    def _strip_keyword(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("keyword must not be blank")
        return value


class KeywordUpdate(BaseModel):
    keyword: str | None = Field(default=None, min_length=1, max_length=255)
    language: str | None = Field(default=None, min_length=2, max_length=10)
    target_source: str | None = Field(default=None, min_length=2, max_length=32)
    is_active: bool | None = None


class KeywordRead(ORMModel):
    id: uuid.UUID
    category_id: uuid.UUID
    keyword: str
    language: str
    target_source: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CourseCreate(BaseModel):
    department: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    url: str | None = Field(default=None, max_length=2048)
    course_type: str = Field(default="lesson", min_length=1, max_length=32)
    category_id: uuid.UUID | None = None
    related_keywords: list[str] = Field(default_factory=list)
    is_active: bool = True

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not value.startswith(("http://", "https://")):
            raise ValueError("url must use http or https")
        return value.strip()


class CourseUpdate(BaseModel):
    department: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    url: str | None = Field(default=None, max_length=2048)
    course_type: str | None = Field(default=None, min_length=1, max_length=32)
    category_id: uuid.UUID | None = None
    related_keywords: list[str] | None = None
    is_active: bool | None = None


class CourseRead(ORMModel):
    id: uuid.UUID
    department: str
    title: str
    description: str | None
    url: str | None
    course_type: str
    category_id: uuid.UUID | None
    related_keywords: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime
