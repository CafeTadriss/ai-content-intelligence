"""Add published_content vector store for duplicate detection.

Requires the pgvector extension. The migration creates the extension when it is
missing so a fresh database is usable without manual SQL. If the database user
is not allowed to install extensions, run ``CREATE EXTENSION vector`` as a
superuser first; the migration then skips the no-op.

Revision ID: c3d7e1f4a920
Revises: b8f2c5d9a104
Create Date: 2026-11-16
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "c3d7e1f4a920"
down_revision: str | None = "b8f2c5d9a104"
branch_labels = None
depends_on = None

EMBEDDING_DIMENSIONS = 1536


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "published_content",
        sa.Column("category_slug", sa.String(length=32), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("angle", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("source_id", sa.String(length=64), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("embedding", Vector(EMBEDDING_DIMENSIONS), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_published_content")),
        sa.UniqueConstraint("content_hash", name="uq_published_content_content_hash"),
    )
    op.create_index(
        "ix_published_content_category_channel",
        "published_content",
        ["category_slug", "channel"],
    )
    # Cosine distance index so similarity lookups stay fast as the archive grows.
    op.execute(
        "CREATE INDEX ix_published_content_embedding_cosine "
        "ON published_content USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.drop_index("ix_published_content_embedding_cosine", table_name="published_content")
    op.drop_index("ix_published_content_category_channel", table_name="published_content")
    op.drop_table("published_content")
