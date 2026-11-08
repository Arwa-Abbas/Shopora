from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from agentic.workflows.state import BootstrapState


def mark_ready(_: BootstrapState) -> BootstrapState:
    return {"status": "ready", "message": "Agentic package imports and graph execution are healthy"}


@lru_cache
def build_bootstrap_graph():
    """Build the minimal graph used by Phase 1 readiness checks."""
    builder = StateGraph(BootstrapState)
    builder.add_node("mark_ready", mark_ready)
    builder.add_edge(START, "mark_ready")
    builder.add_edge("mark_ready", END)
    return builder.compile()


def run_bootstrap_graph() -> BootstrapState:
    return build_bootstrap_graph().invoke(
        {"status": "initializing", "message": "Checking LangGraph"}
    )
