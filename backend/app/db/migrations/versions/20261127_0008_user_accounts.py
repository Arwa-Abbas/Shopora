"""Add real accounts: first and last name and a password hash.

Registration stores a scrypt hash, never the password. The two columns for the name are
optional so the fixed demo accounts, which have neither, keep working.

Revision ID: 20261127_0008
Revises: 20261127_0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261127_0008"
down_revision: str | None = "20261127_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("first_name", sa.String(60), nullable=True))
    op.add_column("users", sa.Column("last_name", sa.String(60), nullable=True))
    op.add_column("users", sa.Column("password_hash", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "password_hash")
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")
