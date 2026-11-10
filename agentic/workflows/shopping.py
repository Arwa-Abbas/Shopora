"""The Phase 5 shopping workflow.

    START -> router -> (conditional)
                        |-> catalog -> response -> END
                        \\-> response ----------> END

The Router picks one minimal route; only routes that need grounded products
pay for a catalog call. Dependencies are injected at build time so the graph
performs no I/O of its own.
"""

from __future__ import annotations

import uuid
from typing import Any

from langgraph.graph import END, START, StateGraph

from agentic.agents import catalog_agent, response_agent, router_agent
from agentic.observability.trace import make_event
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import CATALOG_ROUTES, ShoppingState, initial_state

CATALOG_NODE = "catalog"
RESPONSE_NODE = "response"
ROUTER_NODE = "router"


def select_next_node(state: ShoppingState) -> str:
    """Conditional edge: only catalog-backed routes hit the database."""
    return CATALOG_NODE if state.get("route") in CATALOG_ROUTES else RESPONSE_NODE


def build_shopping_graph(deps: AgentDeps, *, checkpointer: Any | None = None):
    """Compile the shopping graph with `deps` bound to each node."""
    builder = StateGraph(ShoppingState)

    builder.add_node(ROUTER_NODE, lambda state: router_agent.run(state, deps))
    builder.add_node(CATALOG_NODE, lambda state: catalog_agent.run(state, deps))
    builder.add_node(RESPONSE_NODE, lambda state: response_agent.run(state, deps))

    builder.add_edge(START, ROUTER_NODE)
    builder.add_conditional_edges(
        ROUTER_NODE,
        select_next_node,
        {CATALOG_NODE: CATALOG_NODE, RESPONSE_NODE: RESPONSE_NODE},
    )
    builder.add_edge(CATALOG_NODE, RESPONSE_NODE)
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
) -> ShoppingState:
    """Execute one conversational turn and return the final state.

    Persisted conversation context is supplied through ``history``. An optional
    checkpointer can still be injected by callers that need graph snapshots;
    the API does not rely on process-local memory for conversational continuity.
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
                "degraded": final.get("degraded", []),
            },
        )
    ]
    return final
