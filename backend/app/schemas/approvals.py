"""Approval API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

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
