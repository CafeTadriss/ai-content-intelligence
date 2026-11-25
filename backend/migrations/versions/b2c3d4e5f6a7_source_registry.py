"""Unified source registry links and the shared extraction cache.

* ``input_sources`` is the canonical registry: manual submissions, cycle tool
  results and keyword-search results all resolve to one row per dedupe key.
  ``topic_sources`` and ``research_sources`` gain a nullable
  ``input_source_id`` so every derived row points back at its registry entry.
* ``source_cache_entries`` stores one extraction per canonical URL so research
  runs can reuse fetched text instead of downloading the same page again.

Revision ID: b2c3d4e5f6a7
Revises: a7b8c9d0e1f2
Create Date: 2026-11-25
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b2c3d4e5f6a7"
down_revision: str | None = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_cache_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(length=32), server_default=sa.text("'research'"), nullable=False),
        sa.Column("extraction_method", sa.String(length=64), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_cache_entries")),
        sa.UniqueConstraint("canonical_url", name=op.f("uq_source_cache_entries_canonical_url")),
    )
    op.create_index(
        op.f("ix_source_cache_entries_expires_at"),
        "source_cache_entries",
        ["expires_at"],
        unique=False,
    )

    op.add_column(
        "topic_sources",
        sa.Column("input_source_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_topic_sources_input_source_id_input_sources"),
        "topic_sources",
        "input_sources",
        ["input_source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_topic_sources_input_source_id"),
        "topic_sources",
        ["input_source_id"],
        unique=False,
    )

    op.add_column(
        "research_sources",
        sa.Column("input_source_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_research_sources_input_source_id_input_sources"),
        "research_sources",
        "input_sources",
        ["input_source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_research_sources_input_source_id"),
        "research_sources",
        ["input_source_id"],
        unique=False,
    )

    # Backfill existing derived rows so provenance is useful immediately.
    # Canonical URLs win over original URLs; a row is linked at most once.
    op.execute(
        """
        UPDATE topic_sources AS ts
        SET input_source_id = registry.id
        FROM input_sources AS registry
        WHERE ts.input_source_id IS NULL
          AND registry.canonical_url IS NOT NULL
          AND registry.canonical_url = ts.url
        """
    )
    op.execute(
        """
        UPDATE topic_sources AS ts
        SET input_source_id = registry.id
        FROM input_sources AS registry
        WHERE ts.input_source_id IS NULL
          AND registry.original_url = ts.url
        """
    )
    op.execute(
        """
        UPDATE research_sources AS rs
        SET input_source_id = registry.id
        FROM input_sources AS registry
        WHERE rs.input_source_id IS NULL
          AND registry.canonical_url IS NOT NULL
          AND registry.canonical_url = rs.url
        """
    )
    op.execute(
        """
        UPDATE research_sources AS rs
        SET input_source_id = registry.id
        FROM input_sources AS registry
        WHERE rs.input_source_id IS NULL
          AND registry.original_url = rs.url
        """
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_research_sources_input_source_id"), table_name="research_sources")
    op.drop_constraint(
        op.f("fk_research_sources_input_source_id_input_sources"),
        "research_sources",
        type_="foreignkey",
    )
    op.drop_column("research_sources", "input_source_id")

    op.drop_index(op.f("ix_topic_sources_input_source_id"), table_name="topic_sources")
    op.drop_constraint(
        op.f("fk_topic_sources_input_source_id_input_sources"),
        "topic_sources",
        type_="foreignkey",
    )
    op.drop_column("topic_sources", "input_source_id")

    op.drop_index(op.f("ix_source_cache_entries_expires_at"), table_name="source_cache_entries")
    op.drop_table("source_cache_entries")
