"""Router / Planner agent.

Normalizes the user's message into a route plus hard constraints. When a
provider is configured it asks the LLM for a structured decision and validates
it with Pydantic; any failure (network, bad JSON, unknown route) falls back to
the deterministic rules and records a `degraded` marker instead of failing the
turn. The Router selects one minimal route; it never activates every agent.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from agentic.agents.intent_rules import RuleDecision, classify_with_history
from agentic.models.base import LLMError
from agentic.observability.trace import NodeTrace
from agentic.prompts.loader import load_prompt
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ROUTES, ShoppingState

NODE = "router"
AGENT = "RouterAgent"


class RouterConstraints(BaseModel):
    """Hard constraints the user explicitly stated."""

    category: str | None = None
    min_price: float | None = Field(default=None, ge=0)
    max_price: float | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class RouterDecision(BaseModel):
    """Structured output contract for the router prompt."""

    route: str
    search_query: str = ""
    constraints: RouterConstraints = Field(default_factory=RouterConstraints)
    rationale: str = ""


#: JSON Schema handed to the provider's structured-output mode.
ROUTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": list(ROUTES)},
        "search_query": {"type": "string"},
        "constraints": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "nullable": True},
                "min_price": {"type": "number", "nullable": True},
                "max_price": {"type": "number", "nullable": True},
                "min_rating": {"type": "number", "nullable": True},
            },
        },
        "rationale": {"type": "string"},
    },
    "required": ["route", "search_query", "rationale"],
}


def _sanity_check(
    decision: RouterDecision, fallback: RuleDecision
) -> tuple[RouterDecision, bool]:
    """Reject model output that is structurally valid but unusable.

    Returns the decision and whether it had to be repaired from the
    deterministic rules. A repair is reported as degraded rather than passing
    silently, so the trace never hides that the model returned junk.
    """
    if decision.route not in ROUTES:
        raise ValueError(f"unknown route {decision.route!r}")
    repaired = False
    if decision.route == "search" and not decision.search_query.strip():
        # A search with no query is useless; borrow the deterministic query.
        if not fallback.search_query.strip():
            raise ValueError("search route without a query")
        decision = decision.model_copy(update={"search_query": fallback.search_query})
        repaired = True
    constraints = decision.constraints
    if (
        constraints.min_price is not None
        and constraints.max_price is not None
        and constraints.min_price > constraints.max_price
    ):
        raise ValueError("min_price exceeds max_price")
    return decision, repaired


def _from_rules(rule: RuleDecision) -> RouterDecision:
    constraints = dict(rule.constraints)
    # category_hint is advisory only; it is not applied as a hard SQL filter
    # because dataset categories do not match our coarse buckets exactly.
    constraints.pop("category_hint", None)
    return RouterDecision(
        route=rule.route,
        search_query=rule.search_query,
        constraints=RouterConstraints(**constraints),
        rationale=rule.rationale or "deterministic rules",
    )


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Router node: message -> route + constraints."""
    run_id = state.get("run_id", "")
    message = state.get("message", "")
    history = state.get("history", []) or []
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    rule_decision = classify_with_history(message, history)
    decision = _from_rules(rule_decision)
    degraded: list[str] = []
    source = "rules"

    if deps.provider is not None:
        spec = load_prompt("router")
        trace.add("llm_called", data={"model": deps.provider.model, "prompt": spec.name})
        try:
            payload = deps.provider.generate_json(
                system=spec.system_text(),
                user=json.dumps(
                    {"conversation": history[-12:], "current_message": message},
                    ensure_ascii=False,
                ),
                schema=ROUTER_SCHEMA,
                temperature=spec.temperature,
                max_output_tokens=spec.max_output_tokens,
            )
            decision, repaired = _sanity_check(
                RouterDecision.model_validate(payload), rule_decision
            )
            source = "llm_repaired" if repaired else "llm"
            if repaired:
                degraded.append("router_llm_repaired")
                trace.add(
                    "llm_succeeded",
                    status="degraded",
                    message="model omitted a search query; filled from deterministic rules",
                    data={"route": decision.route},
                )
            else:
                trace.add("llm_succeeded", data={"route": decision.route})
        except (LLMError, ValidationError, ValueError) as exc:
            degraded.append("router_llm_fallback")
            trace.add(
                "llm_failed",
                status="degraded",
                message=f"{type(exc).__name__}: {exc}",
                data={"fallback": "deterministic rules"},
            )

    constraints = decision.constraints.to_dict()
    # Dataset main_category values are broad (typically "AMAZON FASHION").
    # Model-generated product labels such as "running shoes" are search terms,
    # not exact database category values, so never apply them as a hard filter.
    constraints.pop("category", None)
    trace.add(
        "router_decision",
        data={
            "route": decision.route,
            "source": source,
            "constraints": constraints,
            "search_query": decision.search_query,
        },
    )

    return {
        "route": decision.route,
        "search_query": decision.search_query,
        "constraints": constraints,
        "router_rationale": decision.rationale,
        "trace": trace.finish(message=f"routed to {decision.route}"),
        "degraded": degraded,
    }
