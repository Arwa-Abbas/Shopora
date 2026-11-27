"""Catalog and review tools reached through the MCP tool layer.

The proposal says the Catalog agent retrieves products "through MCP-enabled tools". The MCP
server (`backend.mcp.server`) is a thin transport over `backend.mcp.tools`, so the agents call
that same tool layer in process: identical argument validation, identical hard bounds, and
identical result shapes to what an external MCP client gets, without a subprocess and a
round-trip on every chat turn.

Anything these functions refuse (an oversized query, an inverted price range) raises
`ToolInputError`, which the calling agent records as a failed tool call rather than passing
unvalidated model input to the database.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from agentic.tools.catalog_tools import _match_reasons
from backend.mcp import tools as mcp_tools

TRANSPORT = "mcp"


def search_catalog(
    db: Session, *, query: str, constraints: dict[str, Any] | None = None, limit: int = 8
) -> tuple[list[dict[str, Any]], int]:
    """``search_products`` MCP tool -> agent candidates, plus the total match count."""
    constraints = constraints or {}
    result = mcp_tools.search_products(
        db,
        query=(query or "")[: mcp_tools.MAX_QUERY_CHARS],
        category=constraints.get("category"),
        store=constraints.get("store"),
        min_price=constraints.get("min_price"),
        max_price=constraints.get("max_price"),
        min_rating=constraints.get("min_rating"),
        sort="relevance",
        page=1,
        page_size=max(1, min(int(limit), mcp_tools.MAX_PAGE_SIZE)),
    )
    candidates: list[dict[str, Any]] = []
    for rank, item in enumerate(result["items"], start=1):
        candidate = {**item, "score": round(1.0 / rank, 4)}
        candidate["match_reasons"] = _match_reasons(constraints, candidate)
        candidates.append(candidate)
    return candidates, int(result["total"])


def get_reviews(
    db: Session, parent_asin: str, *, limit: int = 15
) -> tuple[list[dict[str, Any]], int]:
    """``get_product_reviews`` MCP tool -> agent reviews, plus the product's total reviews."""
    result = mcp_tools.get_product_reviews(
        db,
        parent_asin=parent_asin,
        sort="helpful",
        page=1,
        limit=max(1, min(int(limit), mcp_tools.MAX_REVIEWS)),
    )
    reviews = []
    for review in result["reviews"]:
        stamp = review.get("review_timestamp")
        reviews.append(
            {
                **review,
                "parent_asin": parent_asin,
                "review_timestamp": datetime.fromisoformat(stamp) if stamp else None,
            }
        )
    return reviews, int(result["total_reviews"])
