from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from backend.app.api import catalog as catalog_api
from backend.app.db.models import Product, ProductImage
from backend.app.services.catalog import (
    CatalogSearch,
    build_catalog_statement,
    find_title_match,
    title_match_score,
    total_pages,
)


def _demo_product() -> Product:
    product = Product(
        parent_asin="TEST-SHOE",
        title="Everyday walking shoe",
        main_category="Shoes",
        store="Example Brand",
        description="A lightweight shoe.",
        features=["Lightweight"],
        categories=["Fashion", "Shoes"],
        details={},
        historical_price=49.99,
        average_rating=4.5,
        rating_number=120,
        source="test",
        updated_at=datetime.now(UTC),
    )
    product.images = [
        ProductImage(
            parent_asin=product.parent_asin,
            position=0,
            variant="MAIN",
            thumb_url="https://example.test/thumb.jpg",
            large_url="https://example.test/large.jpg",
            hi_res_url="https://example.test/hi-res.jpg",
        )
    ]
    return product


def test_catalog_query_contains_full_text_filters_sort_and_pagination() -> None:
    statement = build_catalog_statement(
        CatalogSearch(
            query="walking shoe",
            category="Shoes",
            store="Example Brand",
            min_price=20,
            max_price=80,
            min_rating=4,
            sort="price_asc",
            page=2,
            page_size=12,
        )
    )
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "websearch_to_tsquery" in sql
    assert "@@" in sql
    assert "products.main_category" in sql
    assert "products.historical_price ASC NULLS LAST" in sql
    assert statement._offset_clause.value == 12  # type: ignore[union-attr]
    assert statement._limit_clause.value == 12  # type: ignore[union-attr]


def test_total_pages_handles_empty_and_partial_pages() -> None:
    assert total_pages(0, 24) == 0
    assert total_pages(24, 24) == 1
    assert total_pages(25, 24) == 2


def test_catalog_products_endpoint_returns_validated_page(monkeypatch) -> None:
    monkeypatch.setattr(catalog_api, "list_products", lambda _db, _search: ([_demo_product()], 1))
    response = catalog_api.catalog_products(
        db=object(),
        q="shoe",
        category=None,
        store=None,
        min_price=None,
        max_price=None,
        min_rating=4,
        sort="relevance",
        page=1,
        page_size=12,
    )

    assert response.total == 1
    assert response.total_pages == 1
    assert response.query == "shoe"
    assert response.items[0].parent_asin == "TEST-SHOE"
    assert response.items[0].images[0].thumb_url.endswith("thumb.jpg")
    assert response.items[0].images[0].large_url.endswith("large.jpg")


def test_catalog_rejects_inverted_price_range() -> None:
    with pytest.raises(HTTPException) as error:
        catalog_api.catalog_products(
            db=object(),
            q="",
            category=None,
            store=None,
            min_price=100,
            max_price=20,
            min_rating=None,
            sort="relevance",
            page=1,
            page_size=24,
        )
    assert error.value.status_code == 422
    assert error.value.detail == "min_price cannot exceed max_price"


def test_named_title_match_accepts_partial_name_but_rejects_unknown_name() -> None:
    product = {"parent_asin": "A1", "title": "Nike Air Max 9000 Running Shoe"}
    assert title_match_score("Nike Air Max 9000", product["title"]) >= 0.8
    assert find_title_match("Nike Air Max 9000", [product]) == product
    assert find_title_match("Zorbonix jacket", [product]) is None


def test_named_title_match_never_accepts_an_unrelated_top_hit() -> None:
    candidate = {"parent_asin": "A1", "title": "Adidas Ultraboost"}
    assert find_title_match("Nike Air Max 9000", [candidate]) is None


def test_catalog_missing_product_returns_404(monkeypatch) -> None:
    monkeypatch.setattr(catalog_api, "get_product", lambda _db, _asin: None)
    with pytest.raises(HTTPException) as error:
        catalog_api.catalog_product("UNKNOWN", object())
    assert error.value.status_code == 404
