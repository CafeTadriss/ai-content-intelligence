"""Editorial selection API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class SelectionUpdateRequest(BaseModel):
    topic_ids: list[uuid.UUID] = Field(default_factory=list)


class SelectionSubmitRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=120)
    topic_ids: list[uuid.UUID] = Field(min_length=1)


class SelectedTopicRead(BaseModel):
    id: uuid.UUID
    title: str
    category_id: uuid.UUID
    category_slug: str
    overall_score: float
    long_form_suitability: str
    status: str


class SelectionValidationRead(BaseModel):
    selection_type: str
    valid: bool
    submitted: bool
    required: dict[str, int]
    selected: dict[str, int]
    total_selected: int
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SelectionRead(BaseModel):
    cycle_id: uuid.UUID
    selection_type: str
    submitted: bool
    required: dict[str, int]
    selected: dict[str, int]
    total_selected: int
    topics: list[SelectedTopicRead]
    selected_at: datetime | None
