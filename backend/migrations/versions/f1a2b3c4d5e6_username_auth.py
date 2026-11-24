"""Username-based authentication.

Additive migration:

* ``users.username`` — the login identity. Existing rows are backfilled from the
  lower-cased email (guaranteed unique by the existing email index), then the
  column becomes ``NOT NULL`` with a case-insensitive unique index.
* ``users.email`` becomes optional contact metadata (nullable) because accounts
  are now created by the super admin with a username + password only.

Revision ID: f1a2b3c4d5e6
Revises: d6a1b3c5e7f9
Create Date: 2026-11-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f1a2b3c4d5e6"
down_revision: str | None = "d6a1b3c5e7f9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("username", sa.String(length=150), nullable=True))
    # Legacy accounts: the (unique) email doubles as the initial username.
    op.execute("UPDATE users SET username = lower(email) WHERE username IS NULL")
    op.alter_column("users", "username", nullable=False)
    op.alter_column("users", "email", existing_type=sa.String(length=255), nullable=True)
    op.create_index(
        "ix_users_username_lower",
        "users",
        [sa.text("lower(username)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_users_username_lower", table_name="users")
    # Restore the previous contract; fails loudly if any account has no email.
    op.alter_column("users", "email", existing_type=sa.String(length=255), nullable=False)
    op.drop_column("users", "username")
