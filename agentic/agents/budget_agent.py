"""Budget agent.

Evaluates the retrieved candidates against the user's stated budget and
produces value-for-money signals for the Recommendation agent to weight.

Agentic shape:
- One capability, no tools: it is a pure transformation of state the Catalog
  agent already produced, so it performs no I/O and cannot fail the turn on a
  network or database error.
- No LLM. Budget arithmetic must be reproducible; a model is never asked to
  compute a total, a remaining balance, or a discount.
- It classifies and scores, it does not rank or drop. Candidates that are over
  budget or missing a price stay in state with their flag so the Recommendation
  agent applies the hard constraint and the Response agent can explain it.
"""

from __future__ import annotations

from typing import Any

from agentic.analysis.budget import assess_budget
from agentic.observability.trace import NodeTrace
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "budget"
AGENT = "BudgetAgent"


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Budget node: candidates + constraints -> budget flags and value signals."""
    run_id = state.get("run_id", "")
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    candidates = state.get("candidates", []) or []
    constraints = dict(state.get("constraints", {}) or {})

    if not candidates:
        return {
            "budget_assessment": {},
            "trace": trace.finish(message="no candidates to assess"),
        }

    assessment = assess_budget(candidates, constraints)
    payload = assessment.to_dict()

    trace.add(
        "budget_assessed",
        data={
            "max_price": payload["max_price"],
            "min_price": payload["min_price"],
            "eligible": payload["eligible_count"],
            "over_budget": payload["over_budget_count"],
            "price_unknown": payload["price_unknown_count"],
            "cheapest": payload["cheapest_price"],
            "median": payload["median_price"],
        },
    )

    degraded: list[str] = []
    if payload["max_price"] is not None and payload["eligible_count"] == 0:
        # Not an error: a real, reportable outcome the user must be told about.
        degraded.append("no_candidate_within_budget")

    return {
        "budget_assessment": payload,
        "trace": trace.finish(
            message=(
                f"{payload['eligible_count']} within budget, "
                f"{payload['over_budget_count']} over, "
                f"{payload['price_unknown_count']} unknown"
            )
        ),
        "degraded": degraded,
    }
