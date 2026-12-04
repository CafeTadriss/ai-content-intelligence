"""Research API and structured-output contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel
from app.schemas.workflows import WorkflowRead


class CitedStatement(BaseModel):
    # Caps are sized so the largest permitted brief still fits the
    # ``research_brief_max_output_tokens`` budget: 12+12 statements of 1500
    # characters cannot fit any reasonable output budget and made the model
    # truncate mid-JSON (finish_reason=length) — the main research failure mode.
    statement: str = Field(min_length=5, max_length=400)
    source_indexes: list[int] = Field(min_length=1, max_length=10)

    @field_validator("source_indexes")
    @classmethod
    def _unique_positive_indexes(cls, value: list[int]) -> list[int]:
        if any(index < 1 for index in value):
            raise ValueError("source_indexes must be positive integers")
        if len(set(value)) != len(value):
            raise ValueError("source_indexes must be unique")
        return value


class ResearchStatistic(CitedStatement):
    value: str | None = Field(default=None, max_length=200)


class ResearchBriefDraft(BaseModel):
    """Structured output returned by the research LLM prompt."""

    summary: str = Field(min_length=20, max_length=2000)
    why_matters: str = Field(min_length=10, max_length=1200)
    key_facts: list[CitedStatement] = Field(min_length=2, max_length=8)
    claims: list[CitedStatement] = Field(min_length=1, max_length=6)
    evidence: list[CitedStatement] = Field(min_length=1, max_length=6)
    examples: list[CitedStatement] = Field(default_factory=list, max_length=4)
    statistics: list[ResearchStatistic] = Field(default_factory=list, max_length=6)
    audience_questions: list[str] = Field(min_length=2, max_length=6)
    content_angle: str = Field(min_length=10, max_length=600)
    suggested_cta: str = Field(min_length=3, max_length=300)


class ResearchSourceRead(ORMModel):
    id: uuid.UUID
    research_run_id: uuid.UUID
    url: str
    title: str | None
    snippet: str | None
    extraction_status: str
    http_status: int | None
    source_metadata: dict[str, Any]
    created_at: datetime


class ResearchRunRead(ORMModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    extra_metadata: dict[str, Any]
    created_at: datetime


class ResearchBriefRead(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    research_run_id: uuid.UUID
    version: int
    summary: str
    why_matters: str | None
    key_facts: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    examples: list[str]
    statistics: list[dict[str, Any]]
    audience_questions: list[str]
    content_angle: str | None
    course_reference: dict[str, Any] | None
    sources: list[dict[str, Any]]
    structured_data: dict[str, Any]
    # Validation state surfaced by Phase 1. ``needs_review`` means the brief was
    # produced but did not meet the independent-source target, so a human must
    # check it before content generation.
    validation_status: str = "unvalidated"
    limitations: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ResearchTopicStatusRead(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    status: str
    brief_version: int | None
    source_count: int
    error_message: str | None
    validation_status: str = "unvalidated"
    limitations: list[str] = Field(default_factory=list)


class ResearchProgressRead(BaseModel):
    cycle_id: uuid.UUID
    total_approved: int
    completed: int
    partial: int
    failed: int
    pending: int
    topics: list[ResearchTopicStatusRead]
    workflow: WorkflowRead | None


# --------------------------------------------------------------- Phase 5: plan


class ResearchPlanCaps(BaseModel):
    sources_per_topic: int
    rss_sources_per_topic: int
    youtube_sources_per_topic: int
    search_max_credits_per_run: int
    max_supplementary_queries: int
    min_extracted_sources: int
    min_independent_sources: int


class ResearchPlanStage(BaseModel):
    key: str
    label: str
    detail: str


class ResearchTopicPlan(BaseModel):
    topic_id: uuid.UUID
    title: str
    category_slug: str
    brief_version: int
    primary_sources: int
    rss_feeds_enabled: int
    youtube_enabled: bool
    web_search_queries: list[str]
    cache: dict[str, Any]
    caps: ResearchPlanCaps


class ResearchCyclePlanRead(BaseModel):
    cycle_id: uuid.UUID
    approved_topics: int
    total_topics: int
    caps: ResearchPlanCaps
    stages: list[ResearchPlanStage]
    topics: list[ResearchTopicPlan]


# --------------------------------------------------------------- Phase 5: gaps


class ResearchGapItem(BaseModel):
    kind: str
    reason: str
    detail: str


class ResearchTopicGapsRead(BaseModel):
    topic_id: uuid.UUID
    title: str
    brief_version: int | None = None
    has_run: bool
    evidence: dict[str, int] = Field(default_factory=dict)
    gaps: list[ResearchGapItem] = Field(default_factory=list)
    supplementary_cap: int = 0


class ResearchCycleGapsRead(BaseModel):
    cycle_id: uuid.UUID
    approved_topics: int
    topics: list[ResearchTopicGapsRead]
