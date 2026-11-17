"""Tool health endpoints.

``live=false`` (the default) only inspects configuration and local stores.
``live=true`` performs one tiny request per external tool and is meant for a
manual "check now" action, not for polling.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.tool_health import ToolHealthService

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("/health")
def get_tool_health(
    db: Annotated[Session, Depends(get_db)],
    live: Annotated[bool, Query(description="Run one small network probe per tool")] = False,
) -> dict[str, Any]:
    return ToolHealthService(db).build(live=live)


__all__ = ["router"]
