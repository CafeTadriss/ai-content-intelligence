"""Tool registry and per-call execution records."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ToolExecution(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One structured record per external tool call.

    Attribution (workflow / cycle / topic / agent) plus a bounded, redacted
    summary of inputs and outputs. Raw payloads and secrets are never stored:
    summaries are written by :mod:`app.tools.logging`, which truncates strings
    and removes anything that looks like a credential.
    """

    __tablename__ = "tool_executions"
    __table_args__ = (
        Index("ix_tool_executions_workflow_run_id", "workflow_run_id"),
        Index("ix_tool_executions_discovery_cycle_id", "discovery_cycle_id"),
        Index("ix_tool_executions_topic_id", "topic_id"),
        Index("ix_tool_executions_tool_created_at", "tool", "created_at"),
    )

    tool: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64))
    agent: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="success", nullable=False)
    duration_ms: Mapped[float | None] = mapped_column(Float)
    retries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_runs.id", ondelete="CASCADE")
    )
    discovery_cycle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_cycles.id", ondelete="CASCADE")
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE")
    )

    input_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    output_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)


__all__ = ["ToolExecution"]
