"""Automation policy API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AutomationPolicyRead(BaseModel):
    transition: str
    label: str
    description: str
    enabled: bool
    updated_by: str | None = None
    updated_at: datetime | None = None


class AutomationPoliciesRead(BaseModel):
    policies: list[AutomationPolicyRead]
    human_gates_note: str = Field(
        description="Static reminder that human gates are never automated.",
    )


class AutomationPolicyUpdateItem(BaseModel):
    transition: str = Field(min_length=1, max_length=64)
    enabled: bool


class AutomationPoliciesUpdate(BaseModel):
    policies: list[AutomationPolicyUpdateItem] = Field(min_length=1)
