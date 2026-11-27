"""The agents' MCP-layer tools return what the direct service tools return (real PostgreSQL)."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from agentic.tools import catalog_tools, mcp_bridge, review_tools
from backend.app.db.models import Product, Review

URL = os.environ.get("SHOPORA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SHOPORA_TEST_DATABASE_URL is not set")


@pytest.fixture
def db():
    engine = create_engine(URL)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, autoflush=False, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8]
    product = Product(
        parent_asin=f"BR{tag}"[:10], title=f"zorbquilt jacket {tag}", source="test",
        historical_price=35, average_rating=4.4, rating_number=80, features=[],
        categories=[], details={}, updated_at=datetime.now(UTC),
    )  # fmt: skip
    session.add(product)
    session.flush()
    for i in range(3):
        session.add(
            Review(
                id=f"{product.parent_asin}-{i}", parent_asin=product.parent_asin, rating=5,
                title="great", body="warm and a great fit", helpful_vote=i,
                verified_purchase=True, review_timestamp=datetime.now(UTC), images=[],
            )
        )  # fmt: skip
    session.flush()
    session.info["asin"], session.info["title"] = product.parent_asin, product.title
    yield session
    session.close()
    transaction.rollback()
    connection.close()
    engine.dispose()


def test_search_through_mcp_matches_the_direct_tool(db) -> None:
    constraints = {"max_price": 50.0, "min_rating": 4.0}
    word = "zorbquilt"
    via_mcp, total_mcp = mcp_bridge.search_catalog(db, query=word, constraints=constraints, limit=5)
    direct, total_direct = catalog_tools.search_catalog(
        db, query=word, constraints=constraints, limit=5
    )
    assert total_mcp == total_direct == 1
    assert via_mcp[0]["parent_asin"] == direct[0]["parent_asin"] == db.info["asin"]
    for key in ("title", "historical_price", "average_rating", "price_unknown", "score"):
        assert via_mcp[0][key] == direct[0][key]
    assert via_mcp[0]["match_reasons"] == direct[0]["match_reasons"]


def test_reviews_through_mcp_match_the_direct_tool(db) -> None:
    asin = db.info["asin"]
    via_mcp, total_mcp = mcp_bridge.get_reviews(db, asin, limit=10)
    direct, total_direct = review_tools.get_product_reviews(db, asin, limit=10)
    assert total_mcp == total_direct == 3
    assert [r["id"] for r in via_mcp] == [r["id"] for r in direct]
    assert isinstance(via_mcp[0]["review_timestamp"], datetime)
    assert via_mcp[0]["parent_asin"] == asin


def test_mcp_layer_rejects_input_the_direct_tool_would_pass_through(db) -> None:
    from backend.mcp.tools import ToolInputError

    with pytest.raises(ToolInputError):
        mcp_bridge.search_catalog(db, query="x", constraints={"min_price": 90, "max_price": 10})
