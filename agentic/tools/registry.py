"""Agent dependencies and the tool registry.

The graph is built around an :class:`AgentDeps` bundle rather than importing a
database session or provider directly. That keeps the workflow pure with
respect to I/O: production binds real tools to a request-scoped session, and
tests inject fakes, so routing and orchestration are testable without a
database, a network, or an API key.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.orm import Session

from agentic.models.base import LLMProvider
from agentic.tools.catalog_tools import search_catalog as _search_catalog
from agentic.tools.names import TOOL_NAMES as _TOOL_NAMES
from agentic.tools.review_tools import get_product_reviews as _get_product_reviews

#: (query, constraints, limit) -> (candidates, total_matches)
SearchCatalog = Callable[[str, dict[str, Any], int], "tuple[list[dict[str, Any]], int]"]

#: (parent_asin, limit) -> (reviews, total_reviews_for_product)
GetReviews = Callable[[str, int], "tuple[list[dict[str, Any]], int]"]


class SupportsSearch(Protocol):
    def __call__(
        self, query: str, constraints: dict[str, Any], limit: int
    ) -> tuple[list[dict[str, Any]], int]: ...


@dataclass(frozen=True)
class AgentDeps:
    """Everything the graph needs from the outside world."""

    search_catalog: SearchCatalog
    provider: LLMProvider | None = None
    max_results: int = 8
    #: Review retrieval. ``None`` means the Review agent has no tool and must
    #: degrade rather than invent review evidence.
    get_reviews: GetReviews | None = None
    #: How many top candidates get their reviews read in one turn, and how
    #: many reviews are sampled per product. Both bound the work per turn.
    max_review_products: int = 5
    review_sample_size: int = 15
    #: How many picks the Recommendation agent returns.
    top_k: int = 5

    @property
    def llm_enabled(self) -> bool:
        return self.provider is not None

    @property
    def reviews_enabled(self) -> bool:
        return self.get_reviews is not None


def build_deps(
    db: Session,
    *,
    provider: LLMProvider | None = None,
    max_results: int = 8,
    max_review_products: int = 5,
    review_sample_size: int = 15,
    top_k: int = 5,
) -> AgentDeps:
    """Bind the real catalog and review tools to a request-scoped session."""

    def _search(
        query: str, constraints: dict[str, Any], limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        return _search_catalog(db, query=query, constraints=constraints, limit=limit)

    def _reviews(parent_asin: str, limit: int) -> tuple[list[dict[str, Any]], int]:
        return _get_product_reviews(db, parent_asin, limit=limit)

    return AgentDeps(
        search_catalog=_search,
        provider=provider,
        max_results=max_results,
        get_reviews=_reviews,
        max_review_products=max_review_products,
        review_sample_size=review_sample_size,
        top_k=top_k,
    )


#: Names an agent may reference in its prompt's ``allowed_tools``.
#: Defined in `agentic.tools.names` so prompt validation can import it without
#: pulling in SQLAlchemy; re-exported here for callers that already use it.
TOOL_NAMES = _TOOL_NAMES
