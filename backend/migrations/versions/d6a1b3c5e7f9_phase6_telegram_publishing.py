"""Phase 6: Telegram publishing — policies, durable jobs and message records.

Additive migration. Three tables are introduced:

* ``publishing_policies`` — per-category × channel configuration (unique pair);
* ``publishing_jobs`` — durable outbox with idempotency, retry bookkeeping and
  a payload snapshot; one job per content item × channel;
* ``publishing_attempts`` — one row per execution attempt;
* ``telegram_messages`` — captured Telegram message ids (including follow-up
  chunks of long posts).

Revision ID: d6a1b3c5e7f9
Revises: c5f7a9b1d3e2
Create Date: 2026-11-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d6a1b3c5e7f9"
down_revision: str | None = "c5f7a9b1d3e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publishing_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("categories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(32), nullable=False, server_default="telegram"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("auto_publish", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("target_channel", sa.String(255)),
        sa.Column("updated_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("category_id", "channel", name="uq_publishing_policies_category_channel"),
    )

    op.create_table(
        "publishing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "content_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("publishing_policies.id", ondelete="SET NULL"),
        ),
        sa.Column("channel", sa.String(32), nullable=False, server_default="telegram"),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("target_channel", sa.String(255)),
        sa.Column("claimed_by", sa.String(120)),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("message_id", sa.String(64)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("content_item_id", "channel", name="uq_publishing_jobs_item_channel"),
        sa.UniqueConstraint("idempotency_key", name="uq_publishing_jobs_idempotency_key"),
    )
    op.create_index("ix_publishing_jobs_status_scheduled", "publishing_jobs", ["status", "scheduled_at"])
    op.create_index("ix_publishing_jobs_status_next_attempt", "publishing_jobs", ["status", "next_attempt_at"])

    op.create_table(
        "publishing_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("publishing_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_message", sa.Text()),
        sa.Column("http_status", sa.Integer()),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_publishing_attempts_job_attempt", "publishing_attempts", ["job_id", "attempt_number"]
    )

    op.create_table(
        "telegram_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("publishing_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "content_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chat_username", sa.String(255), nullable=False),
        sa.Column("message_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("text_preview", sa.Text()),
        sa.Column("raw", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("chat_username", "message_id", name="uq_telegram_messages_chat_message"),
    )
    op.create_index("ix_telegram_messages_content_item", "telegram_messages", ["content_item_id"])


def downgrade() -> None:
    op.drop_index("ix_telegram_messages_content_item", table_name="telegram_messages")
    op.drop_table("telegram_messages")
    op.drop_index("ix_publishing_attempts_job_attempt", table_name="publishing_attempts")
    op.drop_table("publishing_attempts")
    op.drop_index("ix_publishing_jobs_status_next_attempt", table_name="publishing_jobs")
    op.drop_index("ix_publishing_jobs_status_scheduled", table_name="publishing_jobs")
    op.drop_table("publishing_jobs")
    op.drop_table("publishing_policies")
