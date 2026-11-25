"""Structured tool-execution log (Phase 4: unified tool registry).

One row per external tool call with attribution to workflow, cycle, topic and
agent, plus bounded redacted summaries. Raw payloads and secrets are never
stored.

Revision ID: c8d9e0f1a2b3
Revises: b2c3d4e5f6a7
Create Date: 2026-11-25
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8d9e0f1a2b3"
down_revision: str | None = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tool_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tool", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("agent", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'success'"), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("retries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("discovery_cycle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "input_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_executions")),
        sa.ForeignKeyConstraint(
            ["workflow_run_id"],
            ["workflow_runs.id"],
            name=op.f("fk_tool_executions_workflow_run_id_workflow_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["discovery_cycle_id"],
            ["discovery_cycles.id"],
            name=op.f("fk_tool_executions_discovery_cycle_id_discovery_cycles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_tool_executions_topic_id_topics"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_tool_executions_workflow_run_id", "tool_executions", ["workflow_run_id"], unique=False
    )
    op.create_index(
        "ix_tool_executions_discovery_cycle_id", "tool_executions", ["discovery_cycle_id"], unique=False
    )
    op.create_index("ix_tool_executions_topic_id", "tool_executions", ["topic_id"], unique=False)
    op.create_index(
        "ix_tool_executions_tool_created_at", "tool_executions", ["tool", "created_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_tool_executions_tool_created_at", table_name="tool_executions")
    op.drop_index("ix_tool_executions_topic_id", table_name="tool_executions")
    op.drop_index("ix_tool_executions_discovery_cycle_id", table_name="tool_executions")
    op.drop_index("ix_tool_executions_workflow_run_id", table_name="tool_executions")
    op.drop_table("tool_executions")
