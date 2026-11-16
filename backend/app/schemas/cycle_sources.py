"""Contracts for attaching input sources and tools to a discovery cycle."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.input_contract import InputContract, InputSourceIngestResponse

SourceTool = Literal["web", "youtube", "rss"]


class CycleSourceCreate(BaseModel):
    category_id: uuid.UUID
    url: str | None = Field(default=None, max_length=2048)
    text: str | None = None
    title: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_url_or_text(self) -> CycleSourceCreate:
        if not (self.url or "").strip() and not (self.text or "").strip():
            raise ValueError("Provide a URL or text for the manual source.")
        return self


class CycleSourceRead(BaseModel):
    items: list[InputContract]
    total: int


class CycleToolRequest(BaseModel):
    category_id: uuid.UUID
    tool: SourceTool
    query: str | None = Field(default=None, max_length=500)
    feed_url: str | None = Field(default=None, max_length=2048)
    max_results: int = Field(default=5, ge=1, le=20)

    @model_validator(mode="after")
    def _require_query(self) -> CycleToolRequest:
        if self.tool == "rss" and not (self.feed_url or "").strip():
            raise ValueError("feed_url is required for the RSS tool.")
        if self.tool != "rss" and not (self.query or "").strip():
            raise ValueError("query is required for search tools.")
        return self


class CycleToolResponse(BaseModel):
    tool: SourceTool
    results: list[dict[str, Any]]
    created: int
    error: str | None = None


__all__ = [
    "CycleSourceCreate",
    "CycleSourceRead",
    "CycleToolRequest",
    "CycleToolResponse",
    "InputSourceIngestResponse",
    "SourceTool",
]
