"""Per-topic channel selection for the unified topic workspace.

A topic may carry an explicit, human-chosen channel list. ``NULL`` keeps the
legacy behaviour (Telegram for every approved topic plus whatever the Reels and
Long-form selections contain). A non-null list is authoritative for content
generation, so choosing only Telegram stops Blog/YouTube/Reels generation.

Revision ID: d2e3f4a5b6c7
Revises: c1a2b3c4d5e6
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d2e3f4a5b6c7"
down_revision: str | None = "c1a2b3c4d5e6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "topics",
        sa.Column("selected_channels", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("topics", "selected_channels")
