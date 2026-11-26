"""Automation policies (Phase 6: policy-driven orchestration).

One opt-in switch per automated pipeline transition. An empty table is the
shipped default: every stage stays human-started, exactly like the
pre-automation baseline. Human gates are never represented here.

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-11-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d9e0f1a2b3c4"
down_revision: str | None = "c8d9e0f1a2b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "automation_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transition", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("updated_by", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_automation_policies")),
    )
    op.create_index(
        "ix_automation_policies_transition",
        "automation_policies",
        ["transition"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_automation_policies_transition", table_name="automation_policies")
    op.drop_table("automation_policies")
