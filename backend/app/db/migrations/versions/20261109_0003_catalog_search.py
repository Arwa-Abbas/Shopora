"""Add PostgreSQL catalog full-text search and filter indexes.

Revision ID: 20261109_0003
Revises: 20261108_0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261109_0003"
down_revision: str | None = "20261108_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("search_document", postgresql.TSVECTOR(), nullable=True))
    op.execute(
        """
        CREATE FUNCTION shopora_products_search_document_update() RETURNS trigger AS $$
        BEGIN
          NEW.search_document :=
            setweight(to_tsvector('english', coalesce(NEW.title, '')), 'A') ||
            setweight(to_tsvector('english', coalesce(NEW.store, '') || ' ' ||
              coalesce(NEW.categories::text, '')), 'B') ||
            setweight(to_tsvector('english', coalesce(NEW.description, '') || ' ' ||
              coalesce(NEW.features::text, '')), 'C');
          RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        UPDATE products SET search_document =
          setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
          setweight(to_tsvector('english', coalesce(store, '') || ' ' ||
            coalesce(categories::text, '')), 'B') ||
          setweight(to_tsvector('english', coalesce(description, '') || ' ' ||
            coalesce(features::text, '')), 'C')
        """
    )
    op.alter_column("products", "search_document", nullable=False)
    op.execute(
        """
        CREATE TRIGGER trg_products_search_document
        BEFORE INSERT OR UPDATE OF title, store, categories, description, features
        ON products FOR EACH ROW
        EXECUTE FUNCTION shopora_products_search_document_update()
        """
    )
    op.create_index(
        "ix_products_search_document", "products", ["search_document"], postgresql_using="gin"
    )
    op.create_index("ix_products_main_category", "products", ["main_category"])
    op.create_index("ix_products_store", "products", ["store"])
    op.create_index("ix_products_historical_price", "products", ["historical_price"])
    op.create_index("ix_products_average_rating", "products", ["average_rating"])
    op.create_index("ix_products_rating_number", "products", ["rating_number"])


def downgrade() -> None:
    op.drop_index("ix_products_rating_number", table_name="products")
    op.drop_index("ix_products_average_rating", table_name="products")
    op.drop_index("ix_products_historical_price", table_name="products")
    op.drop_index("ix_products_store", table_name="products")
    op.drop_index("ix_products_main_category", table_name="products")
    op.drop_index("ix_products_search_document", table_name="products")
    op.execute("DROP TRIGGER trg_products_search_document ON products")
    op.execute("DROP FUNCTION shopora_products_search_document_update()")
    op.drop_column("products", "search_document")
