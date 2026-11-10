"""Response agent.

Writes the user-facing reply. When a provider is configured the LLM writes the
narrative, but only from facts already placed in state by earlier nodes — the
prompt receives a compact fact sheet, never raw database access. Without a
provider (or on failure) a deterministic template produces the same
information. Either way the agent never invents a product, price, or rating.
"""

from __future__ import annotations

import json
from typing import Any

from agentic.models.base import LLMError
from agentic.observability.trace import NodeTrace
from agentic.prompts.loader import load_prompt
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "response"
AGENT = "ResponseAgent"

HISTORICAL_PRICE_NOTE = (
    "Prices come from the Amazon Reviews 2023 dataset and are historical, not live offers."
)

CLARIFY_REPLY = (
    "I can search a local Amazon Fashion catalog for you. Tell me what you are looking for "
    "and any limits that matter, for example \"running shoes under $60 with good reviews\"."
)
SMALLTALK_REPLY = (
    "I am Shopora, a shopping assistant for a local Amazon Fashion catalog. I can search for "
    "products, filter by budget and rating, and show the reviews behind each result. "
    "What are you shopping for?"
)
COMPARE_REPLY = (
    "I can compare products once we have some on screen. Search for what you need first, "
    "then tell me which ones to compare."
)
RECOMMEND_EMPTY_REPLY = (
    "I could not rank anything for that. Nothing in the catalog satisfied every "
    "requirement, so there is no shortlist to justify. Relaxing the budget or the "
    "rating filter would widen it."
)
CART_REPLY = (
    "Cart changes are not enabled yet. When they are, I will always show you exactly what "
    "will be added and wait for your confirmation before changing anything."
)


def _price_text(candidate: dict[str, Any]) -> str:
    price = candidate.get("historical_price")
    return f"${price:,.2f}" if isinstance(price, int | float) else "price unknown"


def _rating_text(candidate: dict[str, Any]) -> str:
    rating = candidate.get("average_rating")
    count = candidate.get("rating_number")
    if not isinstance(rating, int | float):
        return "no rating"
    if isinstance(count, int) and count > 0:
        return f"{rating:.1f}/5 from {count:,} ratings"
    return f"{rating:.1f}/5"


def _fact_sheet(state: ShoppingState) -> str:
    """Compact, grounded facts handed to the LLM. Nothing else is in scope."""
    candidates = state.get("candidates", []) or []
    facts = {
        "user_message": state.get("message", ""),
        "search_query": state.get("search_query", ""),
        "constraints": state.get("constraints", {}),
        "total_matches": state.get("candidate_total", 0),
        "products": [
            {
                "title": c.get("title"),
                "store": c.get("store"),
                "historical_price": c.get("historical_price"),
                "average_rating": c.get("average_rating"),
                "rating_number": c.get("rating_number"),
                "price_unknown": c.get("price_unknown", False),
            }
            for c in candidates[:8]
        ],
    }
    return json.dumps(facts, ensure_ascii=False, indent=2)


def _template_search_reply(state: ShoppingState) -> str:
    candidates = state.get("candidates", []) or []
    constraints = state.get("constraints", {}) or {}
    query = state.get("search_query") or "your request"

    if not candidates:
        relaxable = []
        if constraints.get("max_price") is not None:
            relaxable.append("raising the budget")
        if constraints.get("min_rating") is not None:
            relaxable.append("lowering the rating filter")
        suggestion = f" Try {' or '.join(relaxable)}." if relaxable else " Try different wording."
        return f'Nothing in the catalog matched "{query}".{suggestion}'

    total = state.get("candidate_total", len(candidates))
    lead = f'Found {total:,} matches for "{query}"; here are the top {len(candidates)}.'
    highlights = "; ".join(
        f"{c.get('title', 'Untitled')} at {_price_text(c)} ({_rating_text(c)})"
        for c in candidates[:3]
    )
    has_price = any(isinstance(c.get("historical_price"), int | float) for c in candidates)
    note = f" {HISTORICAL_PRICE_NOTE}" if has_price else ""
    return f"{lead} {highlights}.{note}"


def _recommendation_reply(state: ShoppingState) -> str:
    """The Recommendation agent already wrote a grounded explanation; use it.

    Re-narrating it here would mean a second model call over the same facts,
    with a second chance to drift from them.
    """
    recommendations = state.get("recommendations", {}) or {}
    explanation = str(recommendations.get("explanation") or "").strip()
    if explanation:
        return explanation
    return RECOMMEND_EMPTY_REPLY


def _deterministic_reply(state: ShoppingState) -> str:
    route = state.get("route", "clarify")
    if route == "recommend":
        return _recommendation_reply(state)
    if route == "search":
        return _template_search_reply(state)
    if route == "compare":
        return COMPARE_REPLY
    if route == "cart":
        return CART_REPLY
    if route == "smalltalk":
        return SMALLTALK_REPLY
    return CLARIFY_REPLY


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Response node: state + evidence -> natural-language reply."""
    run_id = state.get("run_id", "")
    route = state.get("route", "clarify")
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    reply = _deterministic_reply(state)
    degraded: list[str] = []

    if route == "recommend":
        # Ownership: the Recommendation agent owns this narrative because it
        # owns the score components behind it. Nothing further to generate.
        return {
            "reply": reply,
            "trace": trace.finish(
                message="passed through the grounded recommendation explanation"
            ),
            "degraded": [],
        }

    # Only the search route benefits from generated prose; the other routes are
    # fixed, safe copy and must not drift between runs.
    if deps.provider is not None and route == "search":
        spec = load_prompt("response")
        trace.add("llm_called", data={"model": deps.provider.model, "prompt": spec.name})
        try:
            result = deps.provider.generate_text(
                system=spec.system_text(),
                user=_fact_sheet(state),
                temperature=spec.temperature,
                max_output_tokens=spec.max_output_tokens,
            )
            text = result.text.strip()
            if text:
                reply = text
                trace.add("llm_succeeded", data={"chars": len(text)})
            else:
                degraded.append("response_llm_empty")
                trace.add("llm_failed", status="degraded", message="empty completion")
        except LLMError as exc:
            degraded.append("response_llm_fallback")
            trace.add(
                "llm_failed",
                status="degraded",
                message=str(exc),
                data={"fallback": "deterministic template"},
            )

    return {
        "reply": reply,
        "trace": trace.finish(message=f"replied for route {route}"),
        "degraded": degraded,
    }
