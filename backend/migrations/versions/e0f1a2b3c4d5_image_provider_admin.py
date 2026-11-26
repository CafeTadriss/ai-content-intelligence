"""Image provider administration (Phase 7: workflow A + B).

Adds exactly the three columns the admin UI needs: one deployment-wide
``is_default`` provider, the selectable ``models`` list, and
``last_tested_at`` from the connection test. Secrets remain env-var names.

Revision ID: e0f1a2b3c4d5
Revises: d9e0f1a2b3c4
Create Date: 2026-11-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e0f1a2b3c4d5"
down_revision: str | None = "d9e0f1a2b3c4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "image_provider_configs",
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "image_provider_configs",
        sa.Column(
            "models",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "image_provider_configs",
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("image_provider_configs", "last_tested_at")
    op.drop_column("image_provider_configs", "models")
    op.drop_column("image_provider_configs", "is_default")
