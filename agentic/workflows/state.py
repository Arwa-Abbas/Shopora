"""Typed state for Shopora's LangGraph workflows."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

# Phase 1 readiness graph.


class BootstrapState(TypedDict):
    status: Literal["initializing", "ready"]
    message: str


# Phase 5 shopping workflow.

Route = Literal["search", "recommend", "compare", "cart", "clarify", "smalltalk"]

ROUTES: tuple[Route, ...] = (
    "search",
    "recommend",
    "compare",
    "cart",
    "clarify",
    "smalltalk",
)

#: Routes that need grounded catalog candidates before a reply can be written.
CATALOG_ROUTES: frozenset[str] = frozenset({"search", "recommend"})

#: Routes that additionally need the budget/review/recommendation pipeline.
#: Keeping this narrower than CATALOG_ROUTES is the point: a plain "show me
#: shoes" pays for one catalog call, while "which should I buy" earns the full
#: fan-out. The Router activates the agents a query needs, never all of them.
RECOMMEND_ROUTES: frozenset[str] = frozenset({"recommend"})


class ShoppingState(TypedDict, total=False):
    """State threaded through the shopping graph.

    ``trace`` and ``degraded`` use additive reducers so nodes append to them
    without reading the whole list first, which keeps parallel nodes safe.
    Every other key is owned by exactly one node and is overwritten on write.
    """

    # Identity
    run_id: str
    session_id: str
    user_id: str | None

    # Input
    message: str
    history: list[dict[str, Any]]

    # Router output
    route: Route
    search_query: str
    constraints: dict[str, Any]
    router_rationale: str

    # Catalog output
    candidates: list[dict[str, Any]]
    candidate_total: int

    # Budget output: BudgetAssessment payload (flags + value signals)
    budget_assessment: dict[str, Any]

    # Review output: parent_asin -> ReviewAnalysis payload
    review_analyses: dict[str, Any]

    # Recommendation output: RecommendationResult payload + ordered picks
    recommendations: dict[str, Any]
    ranked_candidates: list[dict[str, Any]]

    # Explicit user preferences (populated by the Phase 8 memory layer)
    preferences: dict[str, Any]

    # Response output
    reply: str

    # Observability
    trace: Annotated[list[dict[str, Any]], operator.add]
    degraded: Annotated[list[str], operator.add]


def initial_state(
    *,
    run_id: str,
    session_id: str,
    message: str,
    user_id: str | None = None,
    history: list[dict[str, Any]] | None = None,
) -> ShoppingState:
    """Build the starting state for one conversational turn."""
    return ShoppingState(
        run_id=run_id,
        session_id=session_id,
        user_id=user_id,
        message=message,
        history=list(history or []),
        trace=[],
        degraded=[],
    )
