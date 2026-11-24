"""Extensible categories.

* ``categories.content_profile`` lets any number of categories reuse the
  existing AI / academic writer, scoring and quality profiles without adding
  new hardcoded slugs to the pipeline.
* ``discovery_cycles.category_targets`` stores the per-category target map for
  a cycle so new categories participate in discovery alongside AI and Academic.

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
Create Date: 2026-11-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7b8c9d0e1f2"
down_revision: str | None = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "categories",
        sa.Column(
            "content_profile",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'academic'"),
        ),
    )
    op.execute("UPDATE categories SET content_profile = 'ai' WHERE slug = 'ai'")
    op.execute("UPDATE categories SET content_profile = 'academic' WHERE slug = 'academic'")

    op.add_column(
        "discovery_cycles",
        sa.Column(
            "category_targets",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    # Backfill existing cycles so progress and dashboards keep their targets.
    op.execute(
        """
        UPDATE discovery_cycles
        SET category_targets = jsonb_build_object(
            'ai', target_ai_count,
            'academic', target_academic_count
        )
        """
    )


def downgrade() -> None:
    op.drop_column("discovery_cycles", "category_targets")
    op.drop_column("categories", "content_profile")
