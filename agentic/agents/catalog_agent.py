"""Catalog agent.

Turns the Router's normalized query and hard constraints into grounded
candidates by calling the catalog tool. There is no LLM in this node: retrieval
and filtering are deterministic and reproducible, which is what makes
Precision@K/Recall@K measurable later.
"""

from __future__ import annotations

from typing import Any

from agentic.observability.trace import NodeTrace
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "catalog"
AGENT = "CatalogAgent"


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Catalog node: query + constraints -> grounded candidates."""
    run_id = state.get("run_id", "")
    query = state.get("search_query", "") or state.get("message", "")
    constraints = dict(state.get("constraints", {}) or {})
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    trace.add(
        "tool_called",
        data={
            "tool": "search_catalog",
            "via": deps.transport,
            "query": query,
            "constraints": constraints,
            "limit": deps.max_results,
        },
    )
    try:
        candidates, total = deps.search_catalog(query, constraints, deps.max_results)
    except Exception as exc:  # noqa: BLE001 - tool boundary must not kill the turn
        trace.add(
            "tool_failed",
            status="error",
            message=f"{type(exc).__name__}: {exc}",
            data={"tool": "search_catalog"},
        )
        return {
            "candidates": [],
            "candidate_total": 0,
            "trace": trace.finish(status="error", message="catalog search failed"),
            "degraded": ["catalog_unavailable"],
        }

    trace.add(
        "tool_succeeded",
        data={"tool": "search_catalog", "returned": len(candidates), "total_matches": total},
    )
    return {
        "candidates": candidates,
        "candidate_total": total,
        "trace": trace.finish(message=f"{len(candidates)} candidates"),
    }
