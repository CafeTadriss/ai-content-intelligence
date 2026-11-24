"""Content, quality and dashboard API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import ContentReviewDecision
from app.schemas.common import Page
from app.schemas.workflows import WorkflowRead


class QualityCheckRead(BaseModel):
    id: uuid.UUID
    content_item_id: uuid.UUID
    status: str
    checks: list[dict[str, Any]]
    explanation: str | None
    suggested_corrections: list[str]
    created_at: datetime


class ContentPlanRead(BaseModel):
    """The persisted, inspectable generation plan for a cycle."""

    cycle_id: uuid.UUID
    total_tasks: int
    expected_counts: dict[str, int]
    tasks: list[dict[str, Any]]
    created_by: str | None = None
    created_at: datetime | None = None


class ContentItemRead(BaseModel):
    id: uuid.UUID
    content_package_id: uuid.UUID
    discovery_cycle_id: uuid.UUID
    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    category_name: str
    channel: str
    status: str
    title: str | None
    body: str
    structured_output: dict[str, Any]
    prompt_name: str
    prompt_version: int
    generation_model: str | None
    generation_provider: str | None
    token_usage: dict[str, Any]
    content_hash: str
    research_brief_id: uuid.UUID | None
    research_brief_version: int | None
    reviewed_by: str | None
    review_note: str | None
    reviewed_at: datetime | None
    error_message: str | None
    revision_count: int = 0
    publication_status: str = "unpublished"
    published_at: datetime | None = None
    publication_reference: str | None = None
    latest_quality: QualityCheckRead | None
    created_at: datetime
    updated_at: datetime


class ContentPackageRead(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    category_name: str = ""
    research_brief_id: uuid.UUID | None
    research_brief_version: int | None
    status: str
    channels: list[str]
    item_statuses: dict[str, str]
    created_at: datetime
    updated_at: datetime


class ChannelProgressRead(BaseModel):
    expected: int
    total: int
    ready: int = 0
    by_status: dict[str, int]


class ContentProgressRead(BaseModel):
    cycle_id: uuid.UUID
    expected_total: int
    generated_total: int
    ready_total: int
    failed_total: int
    expected_by_channel: dict[str, int]
    totals: dict[str, int]
    by_channel: dict[str, ChannelProgressRead]
    is_complete: bool
    workflow: WorkflowRead | None


class ContentItemPage(Page[ContentItemRead]):
    pass


class ContentEditRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    body: str | None = Field(default=None, min_length=1)


class ContentReviewRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=120)
    decision: ContentReviewDecision
    review_note: str | None = Field(default=None, max_length=4000)
    # Required when the duplicate checker finds the same topic with a different
    # angle: the author must state how this piece differs from the old one.
    distinctness_note: str | None = Field(default=None, max_length=2000)


class ContentRevisionRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=120)
    feedback: str = Field(min_length=1, max_length=4000)


class ContentRevisionRead(BaseModel):
    id: uuid.UUID
    version: int
    title: str | None
    quality_status: str | None
    feedback: str | None
    model: str | None
    created_at: datetime


class ContentRevisionListRead(BaseModel):
    item_id: uuid.UUID
    revisions: list[ContentRevisionRead]


class PublicationConfirmRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=120)
    reference: str | None = Field(default=None, max_length=500)
    actor: str | None = Field(default=None, max_length=120)


class QualitySummaryRead(BaseModel):
    cycle_id: uuid.UUID
    items: int
    checks: int
    passed: int
    failed: int
    not_checked: int
    dimension_failures: dict[str, int]


class DashboardPipelineRead(BaseModel):
    discovery_total: int
    discovery_expected: int
    approved: dict[str, int]
    approval_expected: dict[str, int]
    reels: dict[str, int]
    reels_expected: dict[str, int]
    long_form: dict[str, int]
    long_form_expected: dict[str, int]
    research_completed: int
    research_expected: int


class DashboardRead(BaseModel):
    cycle_id: uuid.UUID
    cycle_status: str
    pipeline: DashboardPipelineRead
    content_totals: dict[str, int]
    content_by_channel: dict[str, ChannelProgressRead]
    quality: QualitySummaryRead
    workflows: list[WorkflowRead]
