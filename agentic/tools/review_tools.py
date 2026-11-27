"""Typed review tool adapters.

Same contract as `catalog_tools`: agents never touch SQL or the ORM. These
adapters delegate to `backend.app.services.catalog.list_reviews`, the exact
function the REST API uses, so review retrieval rules live in one place and the
Phase 7 MCP server can wrap these without duplicating logic.

Every field returned here comes from the database. Review text is passed
through verbatim as *data*; nothing in it is interpreted as an instruction.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from backend.app.services.catalog import get_product, list_reviews

#: Hard ceiling on review rows an agent can pull for one product.
MAX_REVIEWS = 25

#: Default sample size. "helpful" ordering puts the reviews the community found
#: most useful first, which is the sample worth reading when we cannot read all.
DEFAULT_REVIEWS = 15


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return None


def to_review(review: Any) -> dict[str, Any]:
    """Project an ORM review into the agent-facing contract."""
    timestamp = getattr(review, "review_timestamp", None)
    return {
        "id": review.id,
        "parent_asin": review.parent_asin,
        "rating": _number(review.rating),
        "title": review.title,
        "body": review.body,
        "helpful_vote": int(getattr(review, "helpful_vote", 0) or 0),
        "verified_purchase": getattr(review, "verified_purchase", None),
        "review_timestamp": timestamp if isinstance(timestamp, datetime) else None,
    }


def get_product_reviews(
    db: Session,
    parent_asin: str,
    *,
    limit: int = DEFAULT_REVIEWS,
    sort: str = "helpful",
) -> tuple[list[dict[str, Any]], int]:
    """Return (reviews, total_for_product), bounded and ordered.

    ``total`` is the count of every review stored for the product, which is
    deliberately reported separately from the sampled rows so callers can say
    "15 of 240" rather than implying they read all of them.
    """
    bounded = max(1, min(int(limit), MAX_REVIEWS))
    chosen = sort if sort in ("helpful", "recent", "rating") else "helpful"
    reviews, total = list_reviews(
        db,
        parent_asin,
        page=1,
        page_size=bounded,
        sort=chosen,  # type: ignore[arg-type]
    )
    return [to_review(review) for review in reviews], int(total)


def get_rating_summary(db: Session, parent_asin: str) -> dict[str, Any]:
    """The catalog's own rating aggregate for a product.

    This is metadata that covers every rating ever left, which is not the same
    population as the review rows we can sample. Kept distinct on purpose.
    """
    product = get_product(db, parent_asin)
    if product is None:
        return {
            "parent_asin": parent_asin,
            "found": False,
            "average_rating": None,
            "rating_number": None,
        }
    return {
        "parent_asin": product.parent_asin,
        "found": True,
        "average_rating": _number(product.average_rating),
        "rating_number": product.rating_number,
    }
