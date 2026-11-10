"""The shopping workflow.

    START -> router -> (conditional)
                        |-> catalog -> (conditional)
                        |               |-> budget --\\
                        |               |              >-> recommendation -> response -> END
                        |               |-> review ---/
                        |               \\-> response ----------------------------------> END
                        \\-> response --------------------------------------------------> END

Two conditional edges carry the agentic behaviour the proposal asks for:
the Router activates only the agents a query needs, and nothing more.

- `clarify`, `smalltalk`, `cart` and `compare` reach the Response agent without
  touching the database at all.
- `search` pays for exactly one catalog call.
- `recommend` additionally fans out to Budget and Review **in parallel**, then
  joins at Recommendation for the final ranking.

The fan-out is safe because of how `ShoppingState` is declared: `trace` and
`degraded` use additive reducers, so two branches appending at once merge
instead of clobbering, and every other key is owned by exactly one node
(Budget writes `budget_assessment`, Review writes `review_analyses`). That is
the invariant that makes parallelism correct here rather than lucky.

Dependencies are injected at build time so the graph performs no I/O of its own.
"""

from __future__ import annotations

import uuid
from typing import Any

from langgraph.graph import END, START, StateGraph

from agentic.agents import (
    budget_agent,
    catalog_agent,
    recommendation_agent,
    response_agent,
    review_agent,
    router_agent,
)
from agentic.observability.trace import make_event
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import (
    CATALOG_ROUTES,
    RECOMMEND_ROUTES,
    ShoppingState,
    initial_state,
)

BUDGET_NODE = "budget"
CATALOG_NODE = "catalog"
RECOMMENDATION_NODE = "recommendation"
RESPONSE_NODE = "response"
REVIEW_NODE = "review"
ROUTER_NODE = "router"


def select_after_router(state: ShoppingState) -> str:
    """Conditional edge: only catalog-backed routes hit the database."""
    return CATALOG_NODE if state.get("route") in CATALOG_ROUTES else RESPONSE_NODE


def select_after_catalog(state: ShoppingState) -> list[str] | str:
    """Conditional edge: fan out to the analysis agents only when ranking.

    Returning a list makes LangGraph schedule both branches in one superstep,
    so Budget and Review run concurrently and join at Recommendation.
    """
    if state.get("route") in RECOMMEND_ROUTES:
        return [BUDGET_NODE, REVIEW_NODE]
    return RESPONSE_NODE


def build_shopping_graph(deps: AgentDeps, *, checkpointer: Any | None = None):
    """Compile the shopping graph with `deps` bound to each node."""
    builder = StateGraph(ShoppingState)

    builder.add_node(ROUTER_NODE, lambda state: router_agent.run(state, deps))
    builder.add_node(CATALOG_NODE, lambda state: catalog_agent.run(state, deps))
    builder.add_node(BUDGET_NODE, lambda state: budget_agent.run(state, deps))
    builder.add_node(REVIEW_NODE, lambda state: review_agent.run(state, deps))
    builder.add_node(
        RECOMMENDATION_NODE, lambda state: recommendation_agent.run(state, deps)
    )
    builder.add_node(RESPONSE_NODE, lambda state: response_agent.run(state, deps))

    builder.add_edge(START, ROUTER_NODE)
    builder.add_conditional_edges(
        ROUTER_NODE,
        select_after_router,
        {CATALOG_NODE: CATALOG_NODE, RESPONSE_NODE: RESPONSE_NODE},
    )
    builder.add_conditional_edges(
        CATALOG_NODE,
        select_after_catalog,
        {
            BUDGET_NODE: BUDGET_NODE,
            REVIEW_NODE: REVIEW_NODE,
            RESPONSE_NODE: RESPONSE_NODE,
        },
    )
    # Fan-in: Recommendation waits for both analysis branches.
    builder.add_edge(BUDGET_NODE, RECOMMENDATION_NODE)
    builder.add_edge(REVIEW_NODE, RECOMMENDATION_NODE)
    builder.add_edge(RECOMMENDATION_NODE, RESPONSE_NODE)
    builder.add_edge(RESPONSE_NODE, END)

    return builder.compile(checkpointer=checkpointer)


def run_turn(
    deps: AgentDeps,
    *,
    message: str,
    session_id: str,
    user_id: str | None = None,
    run_id: str | None = None,
    checkpointer: Any | None = None,
    history: list[dict[str, Any]] | None = None,
    preferences: dict[str, Any] | None = None,
) -> ShoppingState:
    """Execute one conversational turn and return the final state.

    Persisted conversation context is supplied through ``history``, and explicit
    user preferences through ``preferences``. An optional checkpointer can still
    be injected by callers that need graph snapshots; the API does not rely on
    process-local memory for conversational continuity.
    """
    identifier = run_id or str(uuid.uuid4())
    graph = build_shopping_graph(deps, checkpointer=checkpointer)

    state = initial_state(
        run_id=identifier,
        session_id=session_id,
        message=message,
        user_id=user_id,
        history=history,
    )
    if preferences:
        state["preferences"] = dict(preferences)
    state["trace"] = [
        make_event(
            run_id=identifier,
            node="graph",
            agent="ShoppingGraph",
            event_type="run_started",
            data={"session_id": session_id, "llm_enabled": deps.llm_enabled},
        )
    ]

    final: ShoppingState = graph.invoke(
        state, config={"configurable": {"thread_id": session_id}}
    )

    final["trace"] = list(final.get("trace", [])) + [
        make_event(
            run_id=identifier,
            node="graph",
            agent="ShoppingGraph",
            event_type="run_completed",
            status="degraded" if final.get("degraded") else "ok",
            data={
                "route": final.get("route"),
                "candidates": len(final.get("candidates", []) or []),
                "ranked": len(final.get("ranked_candidates", []) or []),
                "agents": sorted(
                    {
                        event.get("agent")
                        for event in final.get("trace", [])
                        if event.get("agent")
                    }
                ),
                "degraded": final.get("degraded", []),
            },
        )
    ]
    return final
