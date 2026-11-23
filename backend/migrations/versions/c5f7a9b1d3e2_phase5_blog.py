"""Phase 5: blog articles.

Additive migration introducing ``blog_articles`` — the public editorial layer
on top of approved blog content items, with an explicit lifecycle
(draft → in_review → approved → scheduled → published), unique slugs and
server-sanitized HTML bodies.

Revision ID: c5f7a9b1d3e2
Revises: b1c2d3e4f5a6
Create Date: 2026-11-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c5f7a9b1d3e2"
down_revision: str | None = "b1c2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "blog_articles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "content_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "topic_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("categories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(255), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("excerpt", sa.String(500)),
        sa.Column("body_markdown", sa.Text(), nullable=False),
        sa.Column("body_html", sa.Text(), nullable=False),
        sa.Column("meta_description", sa.String(200)),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column(
            "cover_asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("image_assets.id", ondelete="SET NULL"),
        ),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.String(255)),
        sa.Column("created_by", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("slug", name="uq_blog_articles_slug"),
        sa.UniqueConstraint("content_item_id", name="uq_blog_articles_content_item"),
    )
    op.create_index("ix_blog_articles_status_published", "blog_articles", ["status", "published_at"])
    op.create_index("ix_blog_articles_category_status", "blog_articles", ["category_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_blog_articles_category_status", table_name="blog_articles")
    op.drop_index("ix_blog_articles_status_published", table_name="blog_articles")
    op.drop_table("blog_articles")
