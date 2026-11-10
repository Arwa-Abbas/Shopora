from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import UserDefinedType

from backend.app.db.base import Base


class Vector384(UserDefinedType):
    cache_ok = True

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: object) -> str:
        return f"vector({self.dimensions})"


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        Index("ix_products_search_document", "search_document", postgresql_using="gin"),
        Index("ix_products_main_category", "main_category"),
        Index("ix_products_store", "store"),
        Index("ix_products_historical_price", "historical_price"),
        Index("ix_products_average_rating", "average_rating"),
        Index("ix_products_rating_number", "rating_number"),
    )

    parent_asin: Mapped[str] = mapped_column(String(20), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    main_category: Mapped[str | None] = mapped_column(String(200))
    store: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    features: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    categories: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    historical_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    average_rating: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    rating_number: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="amazon_fashion_2023")
    search_document: Mapped[str] = mapped_column(TSVECTOR, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductImage.position"
    )


class ProductImage(Base):
    __tablename__ = "product_images"

    parent_asin: Mapped[str] = mapped_column(
        ForeignKey("products.parent_asin", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    variant: Mapped[str | None] = mapped_column(String(40))
    thumb_url: Mapped[str | None] = mapped_column(Text)
    large_url: Mapped[str | None] = mapped_column(Text)
    hi_res_url: Mapped[str | None] = mapped_column(Text)

    product: Mapped[Product] = relationship(back_populates="images")


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_asin: Mapped[str] = mapped_column(
        ForeignKey("products.parent_asin", ondelete="CASCADE"), nullable=False, index=True
    )
    asin: Mapped[str | None] = mapped_column(String(20))
    source_user_id: Mapped[str | None] = mapped_column(String(50))
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    review_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    helpful_vote: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified_purchase: Mapped[bool | None] = mapped_column(Boolean)
    images: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)


class ProductEmbedding(Base):
    __tablename__ = "product_embeddings"
    __table_args__ = (
        Index("ix_product_embeddings_model_version", "model_version"),
        Index(
            "ix_product_embeddings_cosine",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    parent_asin: Mapped[str] = mapped_column(
        ForeignKey("products.parent_asin", ondelete="CASCADE"), primary_key=True
    )
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[str] = mapped_column(Vector384(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
