"""Add per-item research provenance and generation error fields.

Revision ID: a7c41e9b2f60
Revises: e31bf66b1943
Create Date: 2026-11-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c41e9b2f60"
down_revision: str | None = "e31bf66b1943"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "content_items",
        sa.Column("research_brief_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "content_items",
        sa.Column("research_brief_version", sa.Integer(), nullable=True),
    )
    op.add_column(
        "content_items",
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_content_items_research_brief_id_research_briefs"),
        "content_items",
        "research_briefs",
        ["research_brief_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_content_items_research_brief_id_research_briefs"),
        "content_items",
        type_="foreignkey",
    )
    op.drop_column("content_items", "error_message")
    op.drop_column("content_items", "research_brief_version")
    op.drop_column("content_items", "research_brief_id")
