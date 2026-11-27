"""Add user preferences and approval-gated cart actions.

Phase 8: explicit preferences are the memory layer, and every cart mutation is a
``cart_actions`` row that must be approved with a single-use token before it is
applied.

Revision ID: 20261127_0007
Revises: 20261110_0006
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261127_0007"
down_revision: str | None = "20261110_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("source IN ('user', 'chat')", name="ck_user_preferences_source"),
    )
    op.create_table(
        "cart_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_id", sa.String(36)),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column(
            "parent_asin",
            sa.String(20),
            sa.ForeignKey("products.parent_asin", ondelete="CASCADE"),
        ),
        sa.Column("quantity", sa.Integer()),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column(
            "preview",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "result",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "action IN ('add', 'remove', 'set_quantity', 'clear')",
            name="ck_cart_actions_action",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'committed', 'cancelled', 'expired')",
            name="ck_cart_actions_status",
        ),
    )
    op.create_index("ix_cart_actions_user_status", "cart_actions", ["user_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_cart_actions_user_status", table_name="cart_actions")
    op.drop_table("cart_actions")
    op.drop_table("user_preferences")
