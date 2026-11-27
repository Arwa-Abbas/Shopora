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
from agentic.tools import mcp_bridge
from agentic.tools.cart_tools import CartTools, bind_cart_tools
from agentic.tools.catalog_tools import search_catalog as _search_catalog
from agentic.tools.memory_tools import MemoryTools, bind_memory_tools
from agentic.tools.names import TOOL_NAMES as _TOOL_NAMES
from agentic.tools.review_tools import get_product_reviews as _get_product_reviews
from agentic.tools.web_tools import WebSearch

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
    #: Approval-gated cart tools. ``None`` for anonymous sessions: with no account there is
    #: no cart, so the Cart agent can only tell the user to sign in.
    cart: CartTools | None = None
    #: Live web product discovery. ``None`` means the Web agent reports it as unavailable.
    search_web: WebSearch | None = None
    #: Preference memory for signed-in sessions. ``None`` for anonymous ones.
    memory: MemoryTools | None = None
    #: How catalog and review tools are reached: "mcp" (through the MCP tool layer, with its
    #: validation and bounds) or "direct" (the service layer, used by tests and scripts).
    transport: str = "direct"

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
    with_cart: bool = False,
    cart_ttl_seconds: int = 600,
    search_web: WebSearch | None = None,
    use_mcp: bool = True,
) -> AgentDeps:
    """Bind the real catalog and review tools to a request-scoped session.

    By default the catalog and review tools go through the MCP tool layer, as the proposal
    describes; ``use_mcp=False`` calls the service layer directly.
    """

    def _search(
        query: str, constraints: dict[str, Any], limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        if use_mcp:
            return mcp_bridge.search_catalog(db, query=query, constraints=constraints, limit=limit)
        return _search_catalog(db, query=query, constraints=constraints, limit=limit)

    def _reviews(parent_asin: str, limit: int) -> tuple[list[dict[str, Any]], int]:
        if use_mcp:
            return mcp_bridge.get_reviews(db, parent_asin, limit=limit)
        return _get_product_reviews(db, parent_asin, limit=limit)

    return AgentDeps(
        search_catalog=_search,
        provider=provider,
        max_results=max_results,
        get_reviews=_reviews,
        max_review_products=max_review_products,
        review_sample_size=review_sample_size,
        top_k=top_k,
        cart=bind_cart_tools(db, ttl_seconds=cart_ttl_seconds) if with_cart else None,
        search_web=search_web,
        memory=bind_memory_tools(db) if with_cart else None,
        transport=mcp_bridge.TRANSPORT if use_mcp else "direct",
    )


#: Names an agent may reference in its prompt's ``allowed_tools``.
#: Defined in `agentic.tools.names` so prompt validation can import it without
#: pulling in SQLAlchemy; re-exported here for callers that already use it.
TOOL_NAMES = _TOOL_NAMES
