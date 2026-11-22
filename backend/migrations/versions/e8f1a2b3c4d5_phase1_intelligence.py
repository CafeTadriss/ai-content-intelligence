"""Phase 1: topic clusters, governance, auth, visual production, revisioning.

Additive, non-destructive migration. Every new column is nullable or has a
server/default value so existing rows remain valid. No table or column is
dropped, and the downgrade removes only what this migration added.

Revision ID: e8f1a2b3c4d5
Revises: d4e8b2c7f910
Create Date: 2026-11-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8f1a2b3c4d5"
down_revision: str | None = "d4e8b2c7f910"
branch_labels = None
depends_on = None


def _jsonb() -> postgresql.JSONB:
    return postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    # ----------------------------------------------------------- topic clusters
    op.create_table(
        "topic_clusters",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("discovery_cycle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("normalized_title", sa.String(length=512), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("member_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("opportunity_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("score_breakdown", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("merged_into_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["discovery_cycle_id"], ["discovery_cycles.id"], name=op.f("fk_topic_clusters_discovery_cycle_id_discovery_cycles"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], name=op.f("fk_topic_clusters_category_id_categories"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["merged_into_id"], ["topic_clusters.id"], name=op.f("fk_topic_clusters_merged_into_id_topic_clusters"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_clusters")),
        sa.UniqueConstraint(
            "discovery_cycle_id", "category_id", "normalized_title", name="uq_topic_clusters_cycle_category_normalized_title"
        ),
    )
    op.create_index("ix_topic_clusters_cycle_score", "topic_clusters", ["discovery_cycle_id", "opportunity_score"])
    op.create_index("ix_topic_clusters_cycle_status", "topic_clusters", ["discovery_cycle_id", "status"])

    op.add_column("topics", sa.Column("cluster_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        op.f("fk_topics_cluster_id_topic_clusters"), "topics", "topic_clusters", ["cluster_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(op.f("ix_topics_cluster_id"), "topics", ["cluster_id"])

    # -------------------------------------------------------------- audit trail
    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor", sa.String(length=120), nullable=False, server_default="system"),
        sa.Column("details", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index("ix_audit_events_entity", "audit_events", ["entity_type", "entity_id"])
    op.create_index("ix_audit_events_type_created", "audit_events", ["event_type", "created_at"])

    # ---------------------------------------------------------- authentication
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index("ix_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    # ------------------------------------------------------ visual production
    op.create_table(
        "image_guidelines",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("rules", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_image_guidelines")),
    )
    op.create_index("ix_image_guidelines_channel_active", "image_guidelines", ["channel", "is_active"])

    op.create_table(
        "image_provider_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("provider_type", sa.String(length=64), nullable=False),
        sa.Column("base_url", sa.String(length=1024), nullable=False),
        sa.Column("model_name", sa.String(length=255), nullable=False),
        sa.Column("api_key_env_var", sa.String(length=120), nullable=False),
        sa.Column("extra_settings", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_image_provider_configs")),
        sa.UniqueConstraint("name", name=op.f("uq_image_provider_configs_name")),
    )

    op.create_table(
        "visual_briefs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("placement", sa.String(length=64), nullable=False, server_default="cover"),
        sa.Column("aspect_ratio", sa.String(length=16), nullable=False),
        sa.Column("style_notes", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("approved_prompt", sa.Text(), nullable=True),
        sa.Column("approved_by", sa.String(length=120), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("guideline_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["content_item_id"], ["content_items.id"], name=op.f("fk_visual_briefs_content_item_id_content_items"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], name=op.f("fk_visual_briefs_topic_id_topics"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["guideline_id"], ["image_guidelines.id"], name=op.f("fk_visual_briefs_guideline_id_image_guidelines"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visual_briefs")),
        sa.UniqueConstraint("content_item_id", "prompt_version", name="uq_visual_briefs_item_version"),
    )
    op.create_index("ix_visual_briefs_item_status", "visual_briefs", ["content_item_id", "status"])

    op.create_table(
        "image_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("visual_brief_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="generated"),
        sa.Column("storage_path", sa.String(length=1024), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=255), nullable=True),
        sa.Column("prompt_used", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ready"),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("metadata", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["visual_brief_id"], ["visual_briefs.id"], name=op.f("fk_image_assets_visual_brief_id_visual_briefs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["content_item_id"], ["content_items.id"], name=op.f("fk_image_assets_content_item_id_content_items"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_image_assets")),
    )
    op.create_index("ix_image_assets_content_item", "image_assets", ["content_item_id"])
    op.create_index("ix_image_assets_brief", "image_assets", ["visual_brief_id"])

    # ---------------------------------------------------- plans and revisions
    op.create_table(
        "content_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("discovery_cycle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["discovery_cycle_id"], ["discovery_cycles.id"], name=op.f("fk_content_plans_discovery_cycle_id_discovery_cycles"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_plans")),
        sa.UniqueConstraint("discovery_cycle_id", name="uq_content_plans_cycle"),
    )

    op.create_table(
        "content_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("structured_output", _jsonb(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("quality_status", sa.String(length=16), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("prompt_name", sa.String(length=120), nullable=True),
        sa.Column("prompt_version", sa.Integer(), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["content_item_id"], ["content_items.id"], name=op.f("fk_content_revisions_content_item_id_content_items"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_revisions")),
    )
    op.create_index("ix_content_revisions_item_version", "content_revisions", ["content_item_id", "version"])

    # ------------------------------------------------------ existing tables
    op.add_column("workflow_runs", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("workflow_runs", sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("workflow_runs", sa.Column("claimed_by", sa.String(length=120), nullable=True))
    op.add_column("workflow_runs", sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("workflow_runs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("workflow_runs", sa.Column("idempotency_key", sa.String(length=255), nullable=True))
    op.create_unique_constraint("uq_workflow_runs_idempotency_key", "workflow_runs", ["idempotency_key"])

    op.add_column("research_briefs", sa.Column("validation_status", sa.String(length=32), nullable=False, server_default="unvalidated"))
    op.add_column("research_briefs", sa.Column("limitations", _jsonb(), nullable=False, server_default=sa.text("'[]'::jsonb")))

    op.add_column("content_items", sa.Column("revision_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("content_items", sa.Column("publication_status", sa.String(length=32), nullable=False, server_default="unpublished"))
    op.add_column("content_items", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("content_items", sa.Column("publication_reference", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("content_items", "publication_reference")
    op.drop_column("content_items", "published_at")
    op.drop_column("content_items", "publication_status")
    op.drop_column("content_items", "revision_count")

    op.drop_column("research_briefs", "limitations")
    op.drop_column("research_briefs", "validation_status")

    op.drop_constraint("uq_workflow_runs_idempotency_key", "workflow_runs", type_="unique")
    op.drop_column("workflow_runs", "idempotency_key")
    op.drop_column("workflow_runs", "heartbeat_at")
    op.drop_column("workflow_runs", "claimed_at")
    op.drop_column("workflow_runs", "claimed_by")
    op.drop_column("workflow_runs", "max_attempts")
    op.drop_column("workflow_runs", "attempts")

    op.drop_index("ix_content_revisions_item_version", table_name="content_revisions")
    op.drop_table("content_revisions")
    op.drop_table("content_plans")
    op.drop_index("ix_image_assets_brief", table_name="image_assets")
    op.drop_index("ix_image_assets_content_item", table_name="image_assets")
    op.drop_table("image_assets")
    op.drop_index("ix_visual_briefs_item_status", table_name="visual_briefs")
    op.drop_table("visual_briefs")
    op.drop_table("image_provider_configs")
    op.drop_index("ix_image_guidelines_channel_active", table_name="image_guidelines")
    op.drop_table("image_guidelines")
    op.drop_index("ix_users_email_lower", table_name="users")
    op.drop_table("users")
    op.drop_index("ix_audit_events_type_created", table_name="audit_events")
    op.drop_index("ix_audit_events_entity", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index(op.f("ix_topics_cluster_id"), table_name="topics")
    op.drop_constraint(op.f("fk_topics_cluster_id_topic_clusters"), "topics", type_="foreignkey")
    op.drop_column("topics", "cluster_id")
    op.drop_index("ix_topic_clusters_cycle_status", table_name="topic_clusters")
    op.drop_index("ix_topic_clusters_cycle_score", table_name="topic_clusters")
    op.drop_table("topic_clusters")
