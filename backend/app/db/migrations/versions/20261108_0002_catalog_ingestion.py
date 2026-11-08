"""Add catalog, workspace, and ingestion checkpoint schema.

Revision ID: 20261108_0002
Revises: 20261108_0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261108_0002"
down_revision: str | None = "20261108_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("parent_asin", sa.String(20), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("main_category", sa.String(200)),
        sa.Column("store", sa.String(300)),
        sa.Column("description", sa.Text()),
        sa.Column("features", postgresql.JSONB(), nullable=False),
        sa.Column("categories", postgresql.JSONB(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("historical_price", sa.Numeric(12, 2)),
        sa.Column("average_rating", sa.Numeric(3, 2)),
        sa.Column("rating_number", sa.Integer()),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "product_images",
        sa.Column(
            "parent_asin",
            sa.String(20),
            sa.ForeignKey("products.parent_asin", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("variant", sa.String(40)),
        sa.Column("thumb_url", sa.Text()),
        sa.Column("large_url", sa.Text()),
        sa.Column("hi_res_url", sa.Text()),
    )
    op.create_table(
        "reviews",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "parent_asin",
            sa.String(20),
            sa.ForeignKey("products.parent_asin", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("asin", sa.String(20)),
        sa.Column("source_user_id", sa.String(50)),
        sa.Column("rating", sa.Numeric(3, 2), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("body", sa.Text()),
        sa.Column("review_timestamp", sa.DateTime(timezone=True)),
        sa.Column("helpful_vote", sa.Integer(), nullable=False),
        sa.Column("verified_purchase", sa.Boolean()),
        sa.Column("images", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_reviews_parent_asin", "reviews", ["parent_asin"])
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("display_name", sa.String(120)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "missions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("brief", sa.Text()),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("constraints", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_missions_user_id", "missions", ["user_id"])
    op.create_table(
        "carts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "cart_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "cart_id", sa.String(36), sa.ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "parent_asin",
            sa.String(20),
            sa.ForeignKey("products.parent_asin", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.UniqueConstraint("cart_id", "parent_asin", name="uq_cart_item_product"),
        sa.CheckConstraint("quantity > 0", name="ck_cart_item_quantity_positive"),
    )
    op.create_index("ix_cart_items_cart_id", "cart_items", ["cart_id"])
    op.create_table(
        "saved_items",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "parent_asin",
            sa.String(20),
            sa.ForeignKey("products.parent_asin", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "saved_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.create_table(
        "ingestion_checkpoints",
        sa.Column("stage", sa.String(20), primary_key=True),
        sa.Column("source_path", sa.String(1000), nullable=False),
        sa.Column("source_size", sa.BigInteger(), nullable=False),
        sa.Column("source_mtime_ns", sa.BigInteger(), nullable=False),
        sa.Column("next_offset", sa.BigInteger(), nullable=False),
        sa.Column("line_number", sa.BigInteger(), nullable=False),
        sa.Column("stats", postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("ingestion_checkpoints")
    op.drop_table("saved_items")
    op.drop_index("ix_cart_items_cart_id", table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_table("carts")
    op.drop_index("ix_missions_user_id", table_name="missions")
    op.drop_table("missions")
    op.drop_table("users")
    op.drop_index("ix_reviews_parent_asin", table_name="reviews")
    op.drop_table("reviews")
    op.drop_table("product_images")
    op.drop_table("products")
