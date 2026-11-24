"""Discovery and topic API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.discovery import Topic
from app.schemas.common import ORMModel
from app.schemas.workflows import WorkflowRead


class DiscoveryCycleCreate(BaseModel):
    target_ai_count: int | None = Field(default=None, ge=1, le=500)
    target_academic_count: int | None = Field(default=None, ge=1, le=500)
    category_targets: dict[str, int] | None = None


class DiscoveryCycleRead(ORMModel):
    id: uuid.UUID
    status: str
    target_ai_count: int
    target_academic_count: int
    category_targets: dict[str, int] = Field(default_factory=dict)
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    extra_metadata: dict[str, Any]
    created_at: datetime


class CategoryProgressRead(BaseModel):
    slug: str
    name: str
    category_id: uuid.UUID | None
    target: int
    discovered: int
    shortage: int


class DiscoveryProgressRead(BaseModel):
    cycle_id: uuid.UUID
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    categories: list[CategoryProgressRead]
    total_discovered: int
    total_target: int
    workflow: WorkflowRead | None


class TopicSourceRead(ORMModel):
    id: uuid.UUID
    url: str
    title: str | None
    snippet: str | None
    provider: str
    source_metadata: dict[str, Any]
    created_at: datetime


class TopicRead(BaseModel):
    id: uuid.UUID
    discovery_cycle_id: uuid.UUID
    category_id: uuid.UUID
    category_slug: str
    category_name: str
    title: str
    normalized_title: str
    description: str | None
    original_keyword: str | None
    scores: dict[str, float]
    overall_score: float
    recommendation_reason: str | None
    content_angle: str | None
    long_form_suitability: str
    long_form_score: float
    status: str
    source_metadata: dict[str, Any]
    sources: list[TopicSourceRead]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, topic: Topic) -> TopicRead:
        return cls(
            id=topic.id,
            discovery_cycle_id=topic.discovery_cycle_id,
            category_id=topic.category_id,
            category_slug=topic.category.slug if topic.category else "",
            category_name=topic.category.name if topic.category else "",
            title=topic.title,
            normalized_title=topic.normalized_title,
            description=topic.description,
            original_keyword=(topic.original_keyword.keyword if topic.original_keyword else None),
            scores={key: float(value) for key, value in (topic.scores or {}).items()},
            overall_score=topic.overall_score,
            recommendation_reason=topic.recommendation_reason,
            content_angle=topic.content_angle,
            long_form_suitability=topic.long_form_suitability,
            long_form_score=topic.long_form_score,
            status=topic.status,
            source_metadata=topic.source_metadata or {},
            sources=[
                TopicSourceRead.model_validate(source)
                for source in sorted(topic.sources, key=lambda item: item.created_at)
            ],
            created_at=topic.created_at,
            updated_at=topic.updated_at,
        )
