"""Persistence helpers for the tool-execution log."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.tools import ToolExecution


class ToolExecutionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list(
        self,
        *,
        tool: str | None = None,
        workflow_run_id: uuid.UUID | None = None,
        discovery_cycle_id: uuid.UUID | None = None,
        topic_id: uuid.UUID | None = None,
        agent: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ToolExecution], int]:
        filters = []
        if tool is not None:
            filters.append(ToolExecution.tool == tool)
        if workflow_run_id is not None:
            filters.append(ToolExecution.workflow_run_id == workflow_run_id)
        if discovery_cycle_id is not None:
            filters.append(ToolExecution.discovery_cycle_id == discovery_cycle_id)
        if topic_id is not None:
            filters.append(ToolExecution.topic_id == topic_id)
        if agent is not None:
            filters.append(ToolExecution.agent == agent)
        if status is not None:
            filters.append(ToolExecution.status == status)

        stmt = select(ToolExecution).where(*filters).order_by(ToolExecution.created_at.desc())
        total = self.db.scalar(
            select(func.count()).select_from(ToolExecution).where(*filters)
        )
        items = list(self.db.scalars(stmt.limit(limit).offset(offset)))
        return items, int(total or 0)


__all__ = ["ToolExecutionRepository"]
