"""Discovery and topic API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.models.discovery import Topic
from app.schemas.common import ORMModel
from app.schemas.workflows import WorkflowRead


class DiscoveryCycleCreate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    category_id: uuid.UUID | None = None
    target_ai_count: int | None = Field(default=None, ge=1, le=500)
    target_academic_count: int | None = Field(default=None, ge=1, le=500)
    category_targets: dict[str, int] | None = None


class DiscoveryCycleRead(ORMModel):
    id: uuid.UUID
    name: str | None = None
    description: str | None = None
    status: str
    workspace_category_id: uuid.UUID | None = None
    workspace_category_slug: str | None = None
    workspace_category_name: str | None = None
    created_by: str | None = None
    target_ai_count: int
    target_academic_count: int
    category_targets: dict[str, int] = Field(default_factory=dict)
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    extra_metadata: dict[str, Any]
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def _workspace_fields(cls, value: Any) -> Any:
        """Expose the owner's slug/name from the ORM relationship.

        ``model_validate(cycle)`` is used in several routers, so the mapping is
        done here instead of in each response builder.
        """

        if isinstance(value, dict) or not hasattr(value, "id"):
            return value
        category = getattr(value, "workspace_category", None)
        return {
            **{
                key: getattr(value, key)
                for key in (
                    "id",
                    "name",
                    "description",
                    "status",
                    "workspace_category_id",
                    "created_by",
                    "target_ai_count",
                    "target_academic_count",
                    "category_targets",
                    "started_at",
                    "completed_at",
                    "error_message",
                    "extra_metadata",
                    "created_at",
                )
            },
            "workspace_category_slug": category.slug if category else None,
            "workspace_category_name": category.name if category else None,
        }


class CycleStatsRead(BaseModel):
    """Real counters derived from persisted rows, never from UI constants."""

    sources_total: int = 0
    sources_processed: int = 0
    opportunities_total: int = 0
    topics_total: int = 0
    topics_approved: int = 0
    topics_pending: int = 0
    selections_total: int = 0
    content_total: int = 0
    content_approved: int = 0
    content_pending_review: int = 0
    pending_actions: int = 0
    progress_percent: int = 0
    current_stage: str = "ورود منابع"
    last_activity: datetime | None = None


class CycleOverviewRead(DiscoveryCycleRead):
    stats: CycleStatsRead = Field(default_factory=CycleStatsRead)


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
    selected_channels: list[str] | None = None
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
            selected_channels=topic.selected_channels,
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
