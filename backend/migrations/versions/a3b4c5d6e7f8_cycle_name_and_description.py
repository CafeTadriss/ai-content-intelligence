"""Add a human name and description to discovery cycles.

Cycles used to be identified only by their creation date. The workspace now
lets an editor name a cycle and add an optional description, so those values
must be persisted instead of being a client-only note.

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "a3b4c5d6e7f8"
down_revision: str | None = "f2a3b4c5d6e7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("discovery_cycles", sa.Column("name", sa.String(length=255), nullable=True))
    op.add_column("discovery_cycles", sa.Column("description", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("discovery_cycles", "description")
    op.drop_column("discovery_cycles", "name")
