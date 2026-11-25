"""Tool registry, health and execution-log endpoints.

``GET /tools`` lists the unified registry descriptors with a lightweight
"configured" signal. ``GET /tools/executions`` exposes the structured
per-call log with attribution filters; it never contains secret material
because the logger already redacts and bounds every summary.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_editor
from app.repositories.tool_executions import ToolExecutionRepository
from app.services.tool_health import ToolHealthService
from app.tools.registry import list_tools

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("/health")
def get_tool_health(
    db: Annotated[Session, Depends(get_db)],
    live: Annotated[bool, Query(description="Run one small network probe per tool")] = False,
) -> dict[str, Any]:
    return ToolHealthService(db).build(live=live)


class ToolDescriptor(BaseModel):
    key: str
    title: str
    description: str
    area: str
    provider: str | None
    requires_config: str | None
    capabilities: list[str]
    configured: bool


def _configured_flag(requires_config: str | None, settings: Any) -> bool:
    if requires_config is None:
        return True
    value = getattr(settings, requires_config.lower(), None)
    if value is None:
        return False
    if hasattr(value, "get_secret_value"):
        return bool(value.get_secret_value().strip())
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


@router.get("", response_model=list[ToolDescriptor])
def list_registered_tools(
    db: Annotated[Session, Depends(get_db)],
) -> list[ToolDescriptor]:
    from app.core.config import get_settings

    settings = get_settings()
    return [
        ToolDescriptor(
            **spec.as_dict(),
            configured=_configured_flag(spec.requires_config, settings),
        )
        for spec in list_tools()
    ]


class ToolExecutionRead(BaseModel):
    id: uuid.UUID
    tool: str
    provider: str | None
    agent: str | None
    status: str
    duration_ms: float | None
    retries: int
    workflow_run_id: uuid.UUID | None
    discovery_cycle_id: uuid.UUID | None
    topic_id: uuid.UUID | None
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    error: str | None
    created_at: str


@router.get("/executions")
def list_tool_executions(
    db: Annotated[Session, Depends(get_db)],
    _guard: Annotated[None, Depends(require_editor)] = None,
    tool: str | None = Query(default=None, max_length=64),
    workflow_run_id: uuid.UUID | None = Query(default=None),
    discovery_cycle_id: uuid.UUID | None = Query(default=None),
    topic_id: uuid.UUID | None = Query(default=None),
    agent: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    items, total = ToolExecutionRepository(db).list(
        tool=tool,
        workflow_run_id=workflow_run_id,
        discovery_cycle_id=discovery_cycle_id,
        topic_id=topic_id,
        agent=agent,
        status=status,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [
            {
                "id": str(item.id),
                "tool": item.tool,
                "provider": item.provider,
                "agent": item.agent,
                "status": item.status,
                "duration_ms": item.duration_ms,
                "retries": item.retries,
                "workflow_run_id": str(item.workflow_run_id) if item.workflow_run_id else None,
                "discovery_cycle_id": str(item.discovery_cycle_id) if item.discovery_cycle_id else None,
                "topic_id": str(item.topic_id) if item.topic_id else None,
                "input_summary": item.input_summary or {},
                "output_summary": item.output_summary or {},
                "error": item.error,
                "created_at": item.created_at.isoformat(),
            }
            for item in items
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


__all__ = ["router"]
