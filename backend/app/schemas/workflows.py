"""Workflow API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import ORMModel


class WorkflowRead(ORMModel):
    id: uuid.UUID
    workflow_type: str
    discovery_cycle_id: uuid.UUID | None
    status: str
    progress: int
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    extra_metadata: dict[str, Any]
    created_at: datetime


class WorkflowStartResponse(ORMModel):
    workflow_id: uuid.UUID | None = None
    status: str


class WorkflowQueueRead(ORMModel):
    execution_mode: str
    embedded_worker: bool
    pending: int
    running: int
    failed: int
    completed: int
    partial: int
    cancelled: int
    stale_after_seconds: int
