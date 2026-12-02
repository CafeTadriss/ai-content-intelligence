"""Bind manual multi-source submissions to a discovery cycle.

A submission stays an additive grouping over input sources; the optional
``cycle_id`` only records which cycle the batch belongs to so the cycle
workspace can show its own history. Deleting a cycle keeps the sources and the
submission audit trail (``SET NULL``).

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "b4c5d6e7f8a9"
down_revision: str | None = "a3b4c5d6e7f8"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("input_submissions", sa.Column("cycle_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_input_submissions_cycle_id",
        "input_submissions",
        "discovery_cycles",
        ["cycle_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_input_submissions_cycle_created_at", "input_submissions", ["cycle_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_input_submissions_cycle_created_at", table_name="input_submissions")
    op.drop_constraint("fk_input_submissions_cycle_id", "input_submissions", type_="foreignkey")
    op.drop_column("input_submissions", "cycle_id")
