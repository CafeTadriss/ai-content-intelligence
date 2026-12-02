"""Request and response schemas for manual input sources."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.input_contract import InputContract

MAX_TAGS = 20
MAX_TAG_LENGTH = 50


def normalize_tags(values: list[str] | None) -> list[str]:
    """Strip tags, drop empty values, deduplicate and enforce the limits.

    Raises ``ValueError`` with a user-facing message when a limit is exceeded;
    Pydantic turns that into the standard validation-error envelope.
    """
    if values is None:
        return []

    normalized: list[str] = []
    for raw in values:
        tag = str(raw).strip()
        if not tag:
            continue
        if len(tag) > MAX_TAG_LENGTH:
            raise ValueError(f"Each tag must be at most {MAX_TAG_LENGTH} characters")
        if tag not in normalized:
            normalized.append(tag)

    if len(normalized) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags are allowed")
    return normalized


class _ManualInputBase(BaseModel):
    category_id: uuid.UUID
    title: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list)
    # Optional batch membership. Sources remain independently addressable.
    submission_id: uuid.UUID | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _validate_tags(cls, value: Any) -> list[str]:
        return normalize_tags(value)


class ManualWebInput(_ManualInputBase):
    url: str = Field(min_length=1, max_length=2048)


class ManualYouTubeInput(_ManualInputBase):
    url: str = Field(min_length=1, max_length=2048)


class ManualTextInput(_ManualInputBase):
    text: str


class ManualTextBatchInput(BaseModel):
    # The configured batch limit is enforced by the service, which owns settings.
    items: list[ManualTextInput] = Field(min_length=1)
    submission_id: uuid.UUID | None = None


class ManualPdfInput(BaseModel):
    """User-supplied fields for a multipart PDF upload (category comes from the form)."""

    title: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags", mode="before")
    @classmethod
    def _validate_tags(cls, value: Any) -> list[str]:
        return normalize_tags(value)


class ManualTextBatchResultItem(BaseModel):
    index: int
    success: bool
    source: InputContract | None = None
    deduplicated: bool = False
    upgraded: bool = False
    error: str | None = None


class ManualTextBatchResponse(BaseModel):
    items: list[ManualTextBatchResultItem]
    created: int
    duplicates: int
    failed: int


class InputSourceStats(BaseModel):
    total: int
    manual: int
    automated: int
    by_type: dict[str, int]
    by_status: dict[str, int]
    failed: int


class InputSubmissionCreate(BaseModel):
    category_id: uuid.UUID
    cycle_id: uuid.UUID | None = None
    label: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=4000)
    actor: str | None = Field(default=None, max_length=120)


class InputSubmissionCounts(BaseModel):
    total: int = 0
    succeeded: int = 0
    failed: int = 0
    pending: int = 0


class InputSubmissionSummary(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    cycle_id: uuid.UUID | None = None
    category_slug: str
    category_name: str
    label: str | None
    note: str | None
    created_by: str | None
    status: str
    counts: InputSubmissionCounts
    created_at: datetime
    updated_at: datetime


class InputSubmissionRead(InputSubmissionSummary):
    items: list[InputContract]


__all__ = [
    "MAX_TAGS",
    "MAX_TAG_LENGTH",
    "InputSourceStats",
    "InputSubmissionCounts",
    "InputSubmissionCreate",
    "InputSubmissionRead",
    "InputSubmissionSummary",
    "ManualPdfInput",
    "ManualTextBatchInput",
    "ManualTextBatchResponse",
    "ManualTextBatchResultItem",
    "ManualTextInput",
    "ManualWebInput",
    "ManualYouTubeInput",
    "normalize_tags",
]
