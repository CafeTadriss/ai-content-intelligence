"""Visual production API contracts.

Secrets: the provider config responses expose the *name* of the environment
variable that holds the API key — never the key itself.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class VisualBriefCreate(BaseModel):
    actor: str = Field(default="system", max_length=120)
    placement: str = Field(default="cover", max_length=64)


class VisualPromptUpdate(BaseModel):
    prompt_text: str = Field(min_length=1, max_length=4000)
    actor: str = Field(default="system", max_length=120)


class VisualPromptApprove(BaseModel):
    approved_prompt: str = Field(min_length=1, max_length=4000)
    approver: str = Field(min_length=1, max_length=120)


class VisualGenerateRequest(BaseModel):
    """Approve-and-generate in one call.

    When ``approved_prompt`` is provided it is approved first, then generation
    runs with exactly that text. Omit it to generate from an already-approved
    prompt.
    """

    approved_prompt: str | None = Field(default=None, max_length=4000)
    actor: str = Field(default="system", max_length=120)


class VisualBriefRead(BaseModel):
    id: uuid.UUID
    content_item_id: uuid.UUID
    topic_id: uuid.UUID
    channel: str
    placement: str
    aspect_ratio: str
    style_notes: dict[str, Any]
    prompt_text: str
    prompt_version: int
    status: str
    approved_prompt: str | None
    approved_by: str | None
    approved_at: datetime | None
    guideline_id: uuid.UUID | None
    created_at: datetime


class ImageAssetRead(BaseModel):
    id: uuid.UUID
    visual_brief_id: uuid.UUID
    content_item_id: uuid.UUID
    source: str
    content_type: str
    size_bytes: int
    checksum: str
    provider: str | None
    model: str | None
    prompt_used: str | None
    status: str
    is_selected: bool
    original_filename: str | None
    created_at: datetime


class ImageProviderConfigCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider_type: str
    base_url: str = Field(default="", max_length=1024)
    model_name: str = Field(default="", max_length=255)
    api_key_env_var: str = Field(default="", max_length=120)
    # Provider-specific, non-secret options (``size_map``, OpenRouter
    # ``referrer``/``title``). API keys are never accepted or stored here.
    extra_settings: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = False


class ImageProviderConfigUpdate(BaseModel):
    base_url: str | None = Field(default=None, max_length=1024)
    model_name: str | None = Field(default=None, max_length=255)
    api_key_env_var: str | None = Field(default=None, max_length=120)
    extra_settings: dict[str, Any] | None = None
    is_active: bool | None = None


class ImageProviderConfigRead(BaseModel):
    id: uuid.UUID
    name: str
    provider_type: str
    base_url: str
    model_name: str
    # Name of the env var holding the key. The key itself never leaves the env.
    api_key_env_var: str
    extra_settings: dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    created_at: datetime


class ImageGuidelineCreate(BaseModel):
    channel: str
    name: str = Field(min_length=1, max_length=255)
    rules: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True


class ImageGuidelineRead(BaseModel):
    id: uuid.UUID
    channel: str
    name: str
    rules: dict[str, Any]
    is_active: bool
    created_at: datetime
