"""Phase 2: category-scoped RBAC and account governance.

Additive, non-destructive migration:

* ``users.must_change_password`` — forces a password change on first login for
  seeded/bootstrapped accounts (no default passwords policy).
* ``user_categories`` — links a user to the categories they may manage. Admins
  are unrestricted by this table; editors/reviewers/viewers are scoped to the
  linked categories only.

Revision ID: b1c2d3e4f5a6
Revises: e8f1a2b3c4d5
Create Date: 2026-11-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b1c2d3e4f5a6"
down_revision: str | None = "e8f1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "user_categories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("categories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "category_id", name="uq_user_categories_user_category"),
    )
    op.create_index("ix_user_categories_user", "user_categories", ["user_id"])
    op.create_index("ix_user_categories_category", "user_categories", ["category_id"])


def downgrade() -> None:
    op.drop_index("ix_user_categories_category", table_name="user_categories")
    op.drop_index("ix_user_categories_user", table_name="user_categories")
    op.drop_table("user_categories")
    op.drop_column("users", "must_change_password")
