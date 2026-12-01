"""Typed catalog tool adapters.

Agents never touch SQL or the ORM. They call these adapters, which delegate to
the same `backend.app.services` functions the REST API uses, so business rules
exist in exactly one place (and the future MCP server can wrap these too).

Every value returned here comes from the database. Nothing is synthesised.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from backend.app.services.catalog import CatalogSearch, get_product, list_products

#: Hard ceiling on rows an agent can pull in one call.
MAX_RESULTS = 24


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    return None


def _match_reasons(constraints: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    """Explain, from data alone, why this row satisfied the stated constraints."""
    reasons: list[str] = []
    price = candidate.get("historical_price")
    rating = candidate.get("average_rating")
    if constraints.get("max_price") is not None and price is not None:
        reasons.append(f"historical price {price:.2f} is within budget")
    if constraints.get("min_rating") is not None and rating is not None:
        reasons.append(f"rated {rating:.1f} of 5")
    if constraints.get("category"):
        reasons.append(f"category {constraints['category']}")
    if price is None:
        reasons.append("price unknown in dataset")
    return reasons


def to_candidate(product: Any, *, rank: int, constraints: dict[str, Any]) -> dict[str, Any]:
    """Project an ORM product into the agent-facing candidate contract."""
    images = getattr(product, "images", []) or []
    thumb = None
    for image in images:
        thumb = getattr(image, "large_url", None)
        if thumb:
            break
        thumb = getattr(image, "hi_res_url", None)
        if thumb:
            break
        thumb = getattr(image, "thumb_url", None)
        if thumb:
            break
    candidate = {
        "parent_asin": product.parent_asin,
        "title": product.title,
        "store": product.store,
        "main_category": product.main_category,
        "historical_price": _number(product.historical_price),
        "average_rating": _number(product.average_rating),
        "rating_number": product.rating_number,
        "image_url": thumb,
        "source": product.source,
        # Rank-derived relevance; the catalog service already ordered by ts_rank.
        "score": round(1.0 / rank, 4),
        "price_unknown": product.historical_price is None,
    }
    candidate["match_reasons"] = _match_reasons(constraints, candidate)
    return candidate


def search_catalog(
    db: Session,
    *,
    query: str,
    constraints: dict[str, Any] | None = None,
    limit: int = 8,
) -> tuple[list[dict[str, Any]], int]:
    """Search the local catalog with hard constraints applied in SQL.

    Returns (candidates, total_matches). Constraints are passed as structured
    filters, never interpolated into text, so the LLM cannot widen the query.
    """
    constraints = constraints or {}
    bounded_limit = max(1, min(int(limit), MAX_RESULTS))

    search = CatalogSearch(
        query=(query or "").strip(),
        category=constraints.get("category"),
        store=constraints.get("store"),
        min_price=constraints.get("min_price"),
        max_price=constraints.get("max_price"),
        min_rating=constraints.get("min_rating"),
        sort="relevance",
        page=1,
        page_size=bounded_limit,
    )
    products, total = list_products(db, search)
    candidates = [
        to_candidate(product, rank=index, constraints=constraints)
        for index, product in enumerate(products, start=1)
    ]
    return candidates, total


def fetch_product(db: Session, parent_asin: str) -> dict[str, Any] | None:
    """Look up one product by its catalog identifier."""
    product = get_product(db, parent_asin)
    if product is None:
        return None
    return to_candidate(product, rank=1, constraints={})
