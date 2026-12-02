"""Recommendation agent.

The proposal's Recommendation agent "combines product relevance, budget,
ratings/reviews and user preferences to rank and return top-k". It is the only
agent that produces the final ordered list; Catalog, Budget and Review feed it.

Agentic shape:
- **Hard constraints are applied before scoring**, in code, so a high review
  score can never promote an over-budget product (see `analysis.ranking`).
- **The ranking is deterministic.** The LLM is given the already-ordered picks
  and may only write the explanation; it is explicitly told not to reorder, and
  the order it receives is the order returned regardless of what it writes.
- **Explanations are grounded.** Every pick carries `score_components` and
  review `evidence_refs`, and the prompt may use nothing else.
- **Degradation is honest.** With no provider, or on any provider failure, a
  deterministic explanation built from the same components is used and the turn
  is marked degraded.
"""

from __future__ import annotations

import json
from typing import Any

from agentic.analysis.ranking import DEFAULT_WEIGHTS, RecommendationResult, rank_candidates
from agentic.models.base import LLMError
from agentic.observability.trace import NodeTrace
from agentic.prompts.loader import load_prompt
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "recommendation"
AGENT = "RecommendationAgent"


def _fact_sheet(result: RecommendationResult, state: ShoppingState) -> str:
    """Only the computed facts. The model sees nothing it could re-rank on."""
    reviews = state.get("review_analyses", {}) or {}
    picks = []
    for position, item in enumerate(result.candidates, start=1):
        analysis = reviews.get(item.parent_asin, {})
        picks.append(
            {
                "position": position,
                "title": item.candidate.get("title"),
                "store": item.candidate.get("store"),
                "historical_price": item.candidate.get("historical_price"),
                "average_rating": item.candidate.get("average_rating"),
                "rating_number": item.candidate.get("rating_number"),
                "score": round(item.score, 4),
                "score_components": {
                    key: round(value, 4) for key, value in item.score_components.items()
                },
                "labels": item.labels,
                "reasons": item.reasons,
                "review_evidence": {
                    "evidence_refs": item.evidence_refs,
                    "sampled_reviews": analysis.get("sampled_reviews"),
                    "total_reviews": analysis.get("total_reviews"),
                    "bayesian_rating": analysis.get("bayesian_rating"),
                    "pros": analysis.get("pros", []),
                    "cons": analysis.get("cons", []),
                    "caveats": analysis.get("caveats", []),
                    "confidence": analysis.get("confidence"),
                },
            }
        )
    return json.dumps(
        {
            "user_message": state.get("message", ""),
            "search_query": state.get("search_query", ""),
            "constraints": state.get("constraints", {}),
            "budget": {
                key: (state.get("budget_assessment", {}) or {}).get(key)
                for key in ("max_price", "currency", "eligible_count", "cheapest_price")
            },
            "sort_method": result.sort_method,
            "weights": result.weights,
            "picks": picks,
            "excluded": result.excluded[:5],
        },
        ensure_ascii=False,
        indent=2,
        default=str,
    )


def _clip(title: str, limit: int = 90) -> str:
    text = " ".join(str(title).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _deterministic_explanation(result: RecommendationResult) -> str:
    """Explanation built from the same components, with no model involved."""
    if not result.candidates:
        return (
            "Nothing in the catalog satisfied every requirement you gave. "
            "Relaxing the budget or the rating filter would widen the search."
        )

    lines: list[str] = []
    for position, item in enumerate(result.candidates, start=1):
        title = item.candidate.get("title") or "Untitled"
        price = item.candidate.get("historical_price")
        price_text = f"${price:,.2f}" if isinstance(price, int | float) else "price unknown"
        rating = item.candidate.get("average_rating")
        rating_text = f"{rating:.1f}/5" if isinstance(rating, int | float) else "no rating"
        reason = item.reasons[0] if item.reasons else "matches your search"
        lines.append(f"{position}. **{_clip(title)}** — {price_text}, {rating_text} ({reason})")

    body = "\n".join(lines)
    excluded = ""
    if result.excluded:
        excluded = f" {len(result.excluded)} option(s) were ruled out by your constraints."
    tail = f"\n\n{excluded.strip()}" if excluded.strip() else ""
    return f"Top {len(result.candidates)} picks:\n\n{body}{tail}"


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Recommendation node: all signals -> ordered top-k plus an explanation."""
    run_id = state.get("run_id", "")
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    candidates = state.get("candidates", []) or []
    if not candidates:
        return {
            "recommendations": {},
            "trace": trace.finish(message="no candidates to rank"),
        }

    result = rank_candidates(
        candidates=candidates,
        budget_assessment=state.get("budget_assessment", {}),
        review_analyses=state.get("review_analyses", {}),
        constraints=state.get("constraints", {}),
        preferences=state.get("preferences", {}),
        search_query=state.get("search_query", "") or state.get("message", ""),
        top_k=deps.top_k,
        weights=DEFAULT_WEIGHTS,
        # A web snippet often omits the price; that is "not shown", not "too expensive".
        exclude_unknown_price=state.get("route") != "web",
    )

    trace.add(
        "recommendation_ranked",
        data={
            "sort_method": result.sort_method,
            "weights": result.weights,
            "ranked": len(result.candidates),
            "excluded": len(result.excluded),
            "order": [item.parent_asin for item in result.candidates],
            "scores": {item.parent_asin: round(item.score, 4) for item in result.candidates},
        },
    )

    explanation = _deterministic_explanation(result)
    degraded: list[str] = []

    # Web results are explained by the reply template from the same components; a model adds
    # nothing there and would only see untrusted page text.
    if deps.provider is not None and result.candidates and state.get("route") != "web":
        spec = load_prompt("recommendation")
        trace.add("llm_called", data={"model": deps.provider.model, "prompt": spec.name})
        try:
            set_trace_context = getattr(deps.provider, "set_trace_context", None)
            if set_trace_context is not None:
                set_trace_context(
                    run_id=state.get("run_id"),
                    route=state.get("route"),
                    agent="recommendation",
                )
            completion = deps.provider.generate_text(
                system=spec.system_text(),
                user=_fact_sheet(result, state),
                temperature=spec.temperature,
                max_output_tokens=spec.max_output_tokens,
            )
            text = completion.text.strip()
            if text:
                explanation = text
                trace.add("llm_succeeded", data={"chars": len(text)})
            else:
                degraded.append("recommendation_llm_empty")
                trace.add("llm_failed", status="degraded", message="empty completion")
        except LLMError as exc:
            degraded.append("recommendation_llm_fallback")
            trace.add(
                "llm_failed",
                status="degraded",
                message=str(exc),
                data={"fallback": "deterministic explanation"},
            )

    payload = result.to_dict()
    payload["explanation"] = explanation

    return {
        "recommendations": payload,
        # The ranked order is authoritative: downstream nodes and the API read
        # the recommendation order, not the raw retrieval order.
        "ranked_candidates": [item.to_dict() for item in result.candidates],
        "trace": trace.finish(message=f"ranked {len(result.candidates)} picks"),
        "degraded": degraded,
    }
