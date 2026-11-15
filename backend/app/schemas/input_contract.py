"""Shared Input Contract schemas (spec section 4).

Every manual and automated source is exposed through :class:`InputContract` so
that downstream modules never depend on a provider-specific payload shape.
"""

from __future__ import annotations

import copy
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.sources import InputSource

_DISCOVERY_DEFAULTS: dict[str, Any] = {
    "discovery_method": None,
    "discovery_run_id": None,
    "matched_keywords": [],
}
_USER_METADATA_DEFAULTS: dict[str, Any] = {"note": None, "tags": []}
_RAW_CONTENT_DEFAULTS: dict[str, Any] = {"text": None, "content_available": False}


def _with_defaults(defaults: dict[str, Any], stored: dict[str, Any] | None) -> dict[str, Any]:
    """Merge stored JSONB on top of contract defaults without sharing mutables."""
    merged = copy.deepcopy(defaults)
    merged.update(stored or {})
    return merged


class InputSourceTimestamps(BaseModel):
    submitted_at: datetime | None = None
    discovered_at: datetime | None = None


class InputContract(BaseModel):
    source_id: uuid.UUID
    source_type: str
    input_method: str
    priority: int
    category_id: uuid.UUID
    original_url: str | None = None
    canonical_url: str | None = None
    title: str | None = None
    description: str | None = None
    author: str | None = None
    publisher: str | None = None
    language: str | None = None
    thumbnail_url: str | None = None
    published_at: datetime | None = None
    content_updated_at: datetime | None = None
    raw_metadata: dict[str, Any]
    raw_content: dict[str, Any]
    discovery: dict[str, Any]
    user_metadata: dict[str, Any]
    timestamps: InputSourceTimestamps
    processing_status: str
    error: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, source: InputSource) -> InputContract:
        """Assemble the contract from a persisted source row."""
        return cls(
            source_id=source.id,
            source_type=source.source_type,
            input_method=source.input_method,
            priority=source.priority,
            category_id=source.category_id,
            original_url=source.original_url,
            canonical_url=source.canonical_url,
            title=source.title,
            description=source.description,
            author=source.author,
            publisher=source.publisher,
            language=source.language,
            thumbnail_url=source.thumbnail_url,
            published_at=source.published_at,
            content_updated_at=source.content_updated_at,
            raw_metadata=dict(source.raw_metadata or {}),
            raw_content=_with_defaults(_RAW_CONTENT_DEFAULTS, source.raw_content),
            discovery=_with_defaults(_DISCOVERY_DEFAULTS, source.discovery),
            user_metadata=_with_defaults(_USER_METADATA_DEFAULTS, source.user_metadata),
            timestamps=InputSourceTimestamps(
                submitted_at=source.submitted_at,
                discovered_at=source.discovered_at,
            ),
            processing_status=source.processing_status,
            error=source.error,
            created_at=source.created_at,
            updated_at=source.updated_at,
        )


class InputSourceIngestResponse(BaseModel):
    source: InputContract
    deduplicated: bool
    upgraded: bool


__all__ = [
    "InputContract",
    "InputSourceIngestResponse",
    "InputSourceTimestamps",
]
