"""Store versioned product vectors in pgvector.

Revision ID: 20261109_0004
Revises: 20261109_0005

This is the chain head and is intentionally applied last: it needs the pgvector
extension, which a superuser must enable first (CREATE EXTENSION vector). The chat
tables in 0005 do not depend on it, so `alembic upgrade 20261109_0005` brings up
everything except vector retrieval.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from backend.app.db.models.catalog import Vector384

revision: str = "20261109_0004"
down_revision: str | None = "20261109_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "product_embeddings",
        sa.Column(
            "parent_asin",
            sa.String(20),
            sa.ForeignKey("products.parent_asin", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("model_version", sa.String(100), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("embedding", Vector384(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_product_embeddings_model_version", "product_embeddings", ["model_version"])
    op.create_index(
        "ix_product_embeddings_cosine",
        "product_embeddings",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_product_embeddings_cosine", table_name="product_embeddings")
    op.drop_index("ix_product_embeddings_model_version", table_name="product_embeddings")
    op.drop_table("product_embeddings")
