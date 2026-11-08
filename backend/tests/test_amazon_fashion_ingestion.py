import json
from decimal import Decimal

import pytest

from backend.pipelines.ingestion.amazon_fashion import _batch_records, parse_product, parse_review


def test_product_normalization_preserves_historical_price_and_images() -> None:
    product, images = parse_product(
        {
            "parent_asin": "B012345678",
            "title": "  Walking shoes  ",
            "price": "$1,234.50",
            "description": ["Lightweight", "Everyday"],
            "images": [{"variant": "MAIN", "large": "https://example.test/shoe.jpg"}],
        }
    )
    assert product["title"] == "Walking shoes"
    assert product["historical_price"] == Decimal("1234.50")
    assert product["description"] == "Lightweight\nEveryday"
    assert images[0]["position"] == 0
    assert images[0]["parent_asin"] == "B012345678"


def test_review_identity_is_stable_and_invalid_ratings_are_rejected() -> None:
    raw = {
        "parent_asin": "B012345678",
        "user_id": "reviewer-1",
        "timestamp": 1700000000000,
        "rating": 4,
        "text": "Comfortable",
    }
    first = parse_review(raw)
    assert first["id"] == parse_review(raw)["id"]
    assert first["review_timestamp"].year == 2023
    with pytest.raises(ValueError):
        parse_review({**raw, "rating": 6})


def test_batch_counts_invalid_records_and_deduplicates_products() -> None:
    stats = {
        "lines": 0,
        "invalid": 0,
        "missing_price": 0,
        "missing_images": 0,
    }
    valid = json.dumps({"parent_asin": "B012345678", "title": "A", "price": None}).encode()
    revised = json.dumps({"parent_asin": "B012345678", "title": "B", "price": None}).encode()
    products, images = _batch_records("metadata", [valid, b"{broken", revised], stats)
    assert products["B012345678"]["title"] == "B"
    assert images["B012345678"] == []
    assert stats == {"lines": 3, "invalid": 1, "missing_price": 2, "missing_images": 2}
