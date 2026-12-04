"""Approval API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import ApprovalDecision


class ApprovalDecisionInput(BaseModel):
    topic_id: uuid.UUID
    decision: ApprovalDecision
    review_note: str | None = Field(default=None, max_length=2000)


class ApprovalSubmitRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=120)
    decisions: list[ApprovalDecisionInput] = Field(min_length=1)


class ApprovalValidationRead(BaseModel):
    valid: bool
    required: dict[str, int]
    approved: dict[str, int]
    total_approved: int
    errors: list[str]
    warnings: list[str] = Field(default_factory=list)


class ApprovalRead(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    decision: str
    reviewer_id: str
    review_note: str | None
    reviewed_at: datetime


class ApprovalStatusRead(BaseModel):
    cycle_id: uuid.UUID
    required: dict[str, int]
    approved: dict[str, int]
    rejected: dict[str, int]
    needs_review: dict[str, int]
    deferred: dict[str, int] = Field(default_factory=dict)
    pending: dict[str, int]
    total_approved: int
    is_complete: bool
    approvals: list[ApprovalRead]


class ApprovalSubmitRead(ApprovalStatusRead):
    """Approval status plus the research run started by auto-advance."""

    research_workflow_id: uuid.UUID | None = None
    advanced: bool = False


class TopicChannelsUpdate(BaseModel):
    channels: list[str] = Field(min_length=1, max_length=4)
    actor: str = Field(min_length=1, max_length=120)


class TopicChannelsRead(BaseModel):
    topic_id: uuid.UUID
    selected_channels: list[str]


class TopicDecisionRequest(BaseModel):
    decision: Literal["approve", "approve_long_form", "reject"]
    reviewer_id: str = Field(min_length=1, max_length=120)
    channels: list[str] | None = Field(default=None, max_length=4)
    review_note: str | None = Field(default=None, max_length=2000)


class TopicDecisionRead(BaseModel):
    topic_id: uuid.UUID
    status: str
    decision: str
    selected_channels: list[str]
    research_workflow_id: uuid.UUID | None = None
    generation_workflow_id: uuid.UUID | None = None
    generation_started: bool = False
    research_started: bool = False
    note: str | None = None
