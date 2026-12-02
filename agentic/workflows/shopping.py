"""The shopping workflow.

    START -> router -> (conditional)
                        |-> catalog -> search_critic -> (conditional)
                        |               |-> catalog (retry, looser search, at most 3 times)
                        |               |-> budget --\\
                        |               |              >-> recommendation -> response -> END
                        |               |-> review ---/
                        |               \\-> response ----------------------------------> END
                        |-> compare -> response -> END
                        |-> memory -> response -> END
                        |-> web_discovery -> (conditional) budget -> recommendation -> response
                        |-> cart_prepare -> (conditional)
                        |                      |-> cart_approval (interrupt) -> response -> END
                        |                      \\-> response -------------------> END
                        \\-> response --------------------------------------------------> END

Two conditional edges carry the agentic behaviour the proposal asks for:
the Router activates only the agents a query needs, and nothing more.

- `clarify` and `smalltalk` reach the Response agent without touching the database.
- `compare` runs only the Comparison agent (shown or named products, plus their reviews).
- `search` pays for exactly one catalog call.
- `recommend` additionally fans out to Budget and Review **in parallel**, then
  joins at Recommendation for the final ranking.

The fan-out is safe because of how `ShoppingState` is declared: `trace` and
`degraded` use additive reducers, so two branches appending at once merge
instead of clobbering, and every other key is owned by exactly one node
(Budget writes `budget_assessment`, Review writes `review_analyses`). That is
the invariant that makes parallelism correct here rather than lucky.

The cart route is the human-in-the-loop path. ``cart_prepare`` records a pending change;
``cart_approval`` then calls ``interrupt`` and the graph stops, returning control to the
caller with the change still unapplied. :func:`resume_turn` continues the same run once a
person has decided. A change is applied only on an explicit approval.

Dependencies are injected at build time so the graph performs no I/O of its own.
"""

from __future__ import annotations

import uuid
from contextlib import nullcontext
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from agentic.agents import (
    budget_agent,
    cart_agent,
    catalog_agent,
    compare_agent,
    recommendation_agent,
    response_agent,
    review_agent,
    router_agent,
    search_critic_agent,
    web_agent,
)
from agentic.memory import update as memory_update
from agentic.observability.trace import make_event
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import (
    CATALOG_ROUTES,
    RECOMMEND_ROUTES,
    ShoppingState,
    initial_state,
)

BUDGET_NODE = "budget"
CART_APPROVAL_NODE = cart_agent.APPROVE_NODE
CART_PREPARE_NODE = cart_agent.PREPARE_NODE
CATALOG_NODE = "catalog"
COMPARE_NODE = compare_agent.NODE
MEMORY_NODE = memory_update.NODE
RECOMMENDATION_NODE = "recommendation"
RESPONSE_NODE = "response"
REVIEW_NODE = "review"
ROUTER_NODE = "router"
CRITIC_NODE = search_critic_agent.NODE
WEB_NODE = web_agent.NODE


def select_after_router(state: ShoppingState) -> str:
    """Conditional edge: catalog routes search, the cart route prepares, the rest reply."""
    route = state.get("route")
    if route in CATALOG_ROUTES:
        if state.get("memory_then_search"):
            return MEMORY_NODE
        override = state.get("search_override") or {}
        if (
            override.get("refinement")
            and not override.get("fallback")
            and state.get("previous_candidates")
        ):
            return RESPONSE_NODE
        return CATALOG_NODE
    if route == "cart":
        return CART_PREPARE_NODE
    if route == "web":
        return WEB_NODE
    if route == "compare":
        return COMPARE_NODE
    if route == "remember":
        return MEMORY_NODE
    return RESPONSE_NODE


def select_after_cart_prepare(state: ShoppingState) -> str:
    """Conditional edge: stop for approval only when a change is actually pending."""
    return CART_APPROVAL_NODE if state.get("pending_approval") else RESPONSE_NODE


def select_after_memory(state: ShoppingState) -> str:
    """Continue a mixed preference/request turn to catalog search, otherwise respond."""
    if state.get("memory_then_search"):
        return CATALOG_NODE
    return RESPONSE_NODE


def select_after_web(state: ShoppingState) -> str:
    """Conditional edge: analyse web results only when the search found any."""
    return BUDGET_NODE if state.get("candidates") else RESPONSE_NODE


def select_after_critic(state: ShoppingState) -> list[str] | str:
    """Conditional edge: search again when the critic asked for it, else carry on."""
    if state.get("search_retry"):
        return CATALOG_NODE
    return select_after_catalog(state)


def select_after_catalog_search(state: ShoppingState) -> list[str] | str:
    """Run the critic only when poor results have a valid retry."""
    if state.get("route") in RECOMMEND_ROUTES:
        return select_after_catalog(state)
    if search_critic_agent.needs_critique(state):
        return CRITIC_NODE
    return select_after_catalog(state)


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
    builder.add_node(CRITIC_NODE, lambda state: search_critic_agent.run(state))
    builder.add_node(BUDGET_NODE, lambda state: budget_agent.run(state, deps))
    builder.add_node(REVIEW_NODE, lambda state: review_agent.run(state, deps))
    builder.add_node(RECOMMENDATION_NODE, lambda state: recommendation_agent.run(state, deps))
    builder.add_node(MEMORY_NODE, lambda state: memory_update.run(state, deps))
    builder.add_node(COMPARE_NODE, lambda state: compare_agent.run(state, deps))
    builder.add_node(WEB_NODE, lambda state: web_agent.run(state, deps))
    builder.add_node(CART_PREPARE_NODE, lambda state: cart_agent.prepare(state, deps))
    builder.add_node(CART_APPROVAL_NODE, lambda state: cart_agent.approve(state, deps))
    builder.add_node(RESPONSE_NODE, lambda state: response_agent.run(state, deps))

    builder.add_edge(START, ROUTER_NODE)
    builder.add_conditional_edges(
        ROUTER_NODE,
        select_after_router,
        {
            CATALOG_NODE: CATALOG_NODE,
            CART_PREPARE_NODE: CART_PREPARE_NODE,
            WEB_NODE: WEB_NODE,
            COMPARE_NODE: COMPARE_NODE,
            MEMORY_NODE: MEMORY_NODE,
            RESPONSE_NODE: RESPONSE_NODE,
        },
    )
    builder.add_edge(COMPARE_NODE, RESPONSE_NODE)
    builder.add_conditional_edges(
        MEMORY_NODE,
        select_after_memory,
        {CATALOG_NODE: CATALOG_NODE, RESPONSE_NODE: RESPONSE_NODE},
    )
    builder.add_conditional_edges(
        CART_PREPARE_NODE,
        select_after_cart_prepare,
        {CART_APPROVAL_NODE: CART_APPROVAL_NODE, RESPONSE_NODE: RESPONSE_NODE},
    )
    builder.add_edge(CART_APPROVAL_NODE, RESPONSE_NODE)
    builder.add_conditional_edges(
        CATALOG_NODE,
        select_after_catalog_search,
        {
            CRITIC_NODE: CRITIC_NODE,
            BUDGET_NODE: BUDGET_NODE,
            REVIEW_NODE: REVIEW_NODE,
            RESPONSE_NODE: RESPONSE_NODE,
        },
    )
    builder.add_conditional_edges(
        CRITIC_NODE,
        select_after_critic,
        {
            CATALOG_NODE: CATALOG_NODE,
            BUDGET_NODE: BUDGET_NODE,
            REVIEW_NODE: REVIEW_NODE,
            RESPONSE_NODE: RESPONSE_NODE,
        },
    )
    builder.add_conditional_edges(
        WEB_NODE, select_after_web, {BUDGET_NODE: BUDGET_NODE, RESPONSE_NODE: RESPONSE_NODE}
    )
    # Fan-in: Recommendation waits for both analysis branches.
    builder.add_edge(BUDGET_NODE, RECOMMENDATION_NODE)
    builder.add_edge(REVIEW_NODE, RECOMMENDATION_NODE)
    builder.add_edge(RECOMMENDATION_NODE, RESPONSE_NODE)
    builder.add_edge(RESPONSE_NODE, END)

    return builder.compile(checkpointer=checkpointer)


class ApprovalUnavailableError(RuntimeError):
    """No paused run is waiting for this decision.

    The run already finished, was never paused, or the server restarted since it paused (the
    checkpointer is in-process). The pending change in the database expires on its own, so
    the safe recovery is to ask for the change again.
    """


def thread_id_for(session_id: str, run_id: str) -> str:
    """One graph thread per run, not per session.

    A checkpointer merges a new input into any state already stored for its thread, so
    reusing the session as the thread would carry last turn's candidates and cart outcome into
    this one. Conversation continuity comes from persisted history, not from graph state.
    """
    return f"{session_id}:{run_id}"


def _release(checkpointer: Any | None, thread_id: str) -> None:
    """Drop a finished run's checkpoints so the in-process saver does not grow forever."""
    delete = getattr(checkpointer, "delete_thread", None)
    if delete is not None:
        delete(thread_id)


def _run_completed(run_id: str, final: ShoppingState) -> dict[str, Any]:
    return make_event(
        run_id=run_id,
        node="graph",
        agent="ShoppingGraph",
        event_type="run_completed",
        status="degraded" if final.get("degraded") else "ok",
        data={
            "route": final.get("route"),
            "candidates": len(final.get("candidates", []) or []),
            "ranked": len(final.get("ranked_candidates", []) or []),
            "agents": sorted(
                {event.get("agent") for event in final.get("trace", []) if event.get("agent")}
            ),
            "degraded": final.get("degraded", []),
        },
    )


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
    previous_candidates: list[dict[str, Any]] | None = None,
) -> ShoppingState:
    """Execute one conversational turn and return the final state.

    Persisted conversation context is supplied through ``history``, explicit user
    preferences through ``preferences``, and the products shown last turn through
    ``previous_candidates``.

    A turn can *pause*: on the cart route the graph stops at ``cart_approval`` and this
    returns with ``pending_approval`` set and the change not yet applied. That needs a
    ``checkpointer`` (the paused state lives there); continue the run with
    :func:`resume_turn`. A paused run emits no ``run_completed`` event, since it has not
    completed.
    """
    identifier = run_id or str(uuid.uuid4())
    graph = build_shopping_graph(deps, checkpointer=checkpointer)

    state = initial_state(
        run_id=identifier,
        session_id=session_id,
        message=message,
        user_id=user_id,
        history=history,
        previous_candidates=previous_candidates,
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

    thread = thread_id_for(session_id, identifier)
    trace_turn = getattr(deps.provider, "trace_turn", None)
    trace_context = (
        trace_turn(
            run_id=identifier,
            session_id=session_id,
            user_id=user_id,
            message=message,
        )
        if callable(trace_turn)
        else nullcontext(None)
    )
    with trace_context as observation:
        final: ShoppingState = graph.invoke(state, config={"configurable": {"thread_id": thread}})
        update_trace_output = getattr(deps.provider, "update_trace_turn_output", None)
        if callable(update_trace_output):
            update_trace_output(observation, final)

        if final.get("pending_approval"):
            return final

        final["trace"] = list(final.get("trace", [])) + [_run_completed(identifier, final)]
        _release(checkpointer, thread)
        return final


def resume_turn(
    deps: AgentDeps,
    *,
    session_id: str,
    run_id: str,
    decision: str,
    checkpointer: Any,
) -> ShoppingState:
    """Continue a paused run with a human's decision (``"approve"`` or ``"reject"``).

    The graph is rebuilt with ``deps`` for the *current* request, so it holds a live database
    session, and resumes from the checkpoint written when it paused. Raises
    :class:`ApprovalUnavailableError` if nothing is waiting.
    """
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be 'approve' or 'reject'")
    thread = thread_id_for(session_id, run_id)
    config = {"configurable": {"thread_id": thread}}
    graph = build_shopping_graph(deps, checkpointer=checkpointer)
    if CART_APPROVAL_NODE not in (graph.get_state(config).next or ()):
        raise ApprovalUnavailableError("No cart approval is waiting for this conversation.")

    final: ShoppingState = graph.invoke(Command(resume={"decision": decision}), config=config)
    final["trace"] = list(final.get("trace", [])) + [_run_completed(run_id, final)]
    _release(checkpointer, thread)
    return final
