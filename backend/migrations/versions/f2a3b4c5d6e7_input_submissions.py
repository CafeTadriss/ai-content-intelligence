"""Manual input submissions: group multi-source batches without coupling items.

Adds two tables only (``input_submissions`` and ``input_submission_items``).
Existing input sources keep their lifecycle; a submission is an additive
grouping that can be removed without deleting sources (the membership rows
cascade, the sources do not).

Revision ID: f2a3b4c5d6e7
Revises: e0f1a2b3c4d5
Create Date: 2026-11-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2a3b4c5d6e7"
down_revision: str | None = "e0f1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "input_submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name="fk_input_submissions_category_id_categories",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_input_submissions_category_created_at",
        "input_submissions",
        ["category_id", "created_at"],
    )

    op.create_table(
        "input_submission_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["input_submissions.id"],
            name="fk_input_submission_items_submission_id_input_submissions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["input_sources.id"],
            name="fk_input_submission_items_source_id_input_sources",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "submission_id",
            "source_id",
            name="uq_input_submission_items_submission_source",
        ),
    )
    op.create_index(
        "ix_input_submission_items_submission_position",
        "input_submission_items",
        ["submission_id", "position"],
    )


def downgrade() -> None:
    op.drop_index("ix_input_submission_items_submission_position", table_name="input_submission_items")
    op.drop_table("input_submission_items")
    op.drop_index("ix_input_submissions_category_created_at", table_name="input_submissions")
    op.drop_table("input_submissions")
