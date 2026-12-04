"""Workspace ownership, notifications and honest publication records.

Adds the columns needed by the platform-completion pass:

* ``discovery_cycles.workspace_category_id`` — a cycle belongs to one
  category workspace (AI or academic). NULL keeps legacy shared cycles valid.
* ``notifications`` — per-user persisted in-app notifications.
* ``publishing_jobs`` delivery metadata — manual channel records, external
  references and step-level progress for resumable Telegram sends.
* ``visual_briefs`` generation state — honest idle/generating/completed/failed
  states instead of fabricated percentages.

Revision ID: c1a2b3c4d5e6
Revises: b4c5d6e7f8a9
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c1a2b3c4d5e6"
down_revision: str | None = "b4c5d6e7f8a9"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # ------------------------------------------------------------- workspaces
    op.add_column("discovery_cycles", sa.Column("workspace_category_id", sa.UUID(), nullable=True))
    op.add_column("discovery_cycles", sa.Column("created_by", sa.String(length=255), nullable=True))
    op.create_foreign_key(
        "fk_discovery_cycles_workspace_category_id",
        "discovery_cycles",
        "categories",
        ["workspace_category_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_discovery_cycles_workspace_category_id",
        "discovery_cycles",
        ["workspace_category_id"],
    )

    # ---------------------------------------------------------- notifications
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("category_id", sa.UUID(), nullable=True),
        sa.Column("cycle_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("link", sa.String(length=500), nullable=True),
        sa.Column("dedupe_key", sa.String(length=255), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cycle_id"], ["discovery_cycles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
    )
    op.create_index(
        "ix_notifications_user_unread_created",
        "notifications",
        ["user_id", "read_at", "created_at"],
    )
    op.create_index("ix_notifications_category_created", "notifications", ["category_id", "created_at"])

    # ------------------------------------------------------------ publishing
    op.add_column(
        "publishing_jobs",
        sa.Column("publication_mode", sa.String(length=16), server_default="automatic", nullable=False),
    )
    op.add_column("publishing_jobs", sa.Column("external_reference", sa.String(length=500), nullable=True))
    op.add_column("publishing_jobs", sa.Column("published_by", sa.String(length=255), nullable=True))
    op.add_column("publishing_jobs", sa.Column("note", sa.Text(), nullable=True))
    op.add_column(
        "publishing_jobs",
        sa.Column("progress", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )

    # --------------------------------------------------------------- visuals
    op.add_column(
        "visual_briefs",
        sa.Column("generation_status", sa.String(length=24), server_default="idle", nullable=False),
    )
    op.add_column("visual_briefs", sa.Column("generation_error", sa.Text(), nullable=True))
    op.add_column("visual_briefs", sa.Column("generation_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("visual_briefs", sa.Column("generation_completed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("visual_briefs", "generation_completed_at")
    op.drop_column("visual_briefs", "generation_started_at")
    op.drop_column("visual_briefs", "generation_error")
    op.drop_column("visual_briefs", "generation_status")

    op.drop_column("publishing_jobs", "progress")
    op.drop_column("publishing_jobs", "note")
    op.drop_column("publishing_jobs", "published_by")
    op.drop_column("publishing_jobs", "external_reference")
    op.drop_column("publishing_jobs", "publication_mode")

    op.drop_index("ix_notifications_category_created", table_name="notifications")
    op.drop_index("ix_notifications_user_unread_created", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_discovery_cycles_workspace_category_id", table_name="discovery_cycles")
    op.drop_constraint(
        "fk_discovery_cycles_workspace_category_id",
        "discovery_cycles",
        type_="foreignkey",
    )
    op.drop_column("discovery_cycles", "created_by")
    op.drop_column("discovery_cycles", "workspace_category_id")
