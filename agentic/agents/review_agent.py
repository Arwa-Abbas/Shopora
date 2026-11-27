"""Rating/Review agent.

The proposal asks this agent to "evaluate product ratings and available review
information". A star average is not enough for that: two products can both sit
at 4.0 while one is backed by thousands of helpful, verified reviews praising
fit and durability, and the other by six unverified reviews complaining the
sizing is wrong. This agent reads the actual review corpus for the leading
candidates and produces a per-product `ReviewAnalysis` whose `quality_score`
separates those two cases, so the Recommendation agent can rank on review
quality rather than on a rounded star value.

Agentic shape:
- It owns one capability and one tool (`get_product_reviews`); it never ranks
  the final list and never touches price.
- All scoring is deterministic (`agentic.analysis.reviews`), so the numbers a
  recommendation is justified with are reproducible. No LLM runs here.
- Work is bounded: only the top `max_review_products` candidates are read, with
  `review_sample_size` reviews each.
- Every claim carries `evidence_refs` (real review ids). Missing reviews are
  reported as missing, never inferred from the title or the price.
"""

from __future__ import annotations

from typing import Any

from agentic.analysis.reviews import ReviewAnalysis, analyze_reviews, review_snippets
from agentic.observability.trace import NodeTrace
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "review"
AGENT = "ReviewAgent"


def _candidate_subjects(state: ShoppingState, limit: int) -> list[dict[str, Any]]:
    """The candidates worth spending review reads on, highest relevance first."""
    candidates = state.get("candidates", []) or []
    return [c for c in candidates[:limit] if c.get("parent_asin")]


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Review node: candidates -> per-product review analysis keyed by ASIN."""
    run_id = state.get("run_id", "")
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    subjects = _candidate_subjects(state, deps.max_review_products)
    if not subjects:
        return {
            "review_analyses": {},
            "trace": trace.finish(message="no candidates to review"),
        }

    if not deps.reviews_enabled:
        # No tool: degrade loudly. Inventing review sentiment would corrupt the
        # ranking that depends on it.
        trace.add(
            "tool_failed",
            status="degraded",
            message="no review tool bound; review scoring skipped",
            data={"tool": "get_product_reviews"},
        )
        return {
            "review_analyses": {},
            "trace": trace.finish(status="degraded", message="review tool unavailable"),
            "degraded": ["reviews_unavailable"],
        }

    trace.add(
        "tool_called",
        data={
            "tool": "get_product_reviews",
            "via": deps.transport,
            "products": [c["parent_asin"] for c in subjects],
            "sample_size": deps.review_sample_size,
        },
    )

    analyses: dict[str, dict[str, Any]] = {}
    degraded: list[str] = []
    failures = 0
    reviews_read = 0

    for candidate in subjects:
        asin = str(candidate["parent_asin"])
        try:
            reviews, total = deps.get_reviews(asin, deps.review_sample_size)
        except Exception as exc:  # noqa: BLE001 - tool boundary must not kill the turn
            failures += 1
            trace.add(
                "tool_failed",
                status="error",
                message=f"{type(exc).__name__}: {exc}",
                data={"tool": "get_product_reviews", "parent_asin": asin},
            )
            continue

        reviews_read += len(reviews)
        analysis: ReviewAnalysis = analyze_reviews(
            parent_asin=asin,
            reviews=reviews,
            total_reviews=total,
            aggregate_rating=candidate.get("average_rating"),
            rating_number=candidate.get("rating_number"),
        )
        payload = analysis.to_dict()
        # Bounded, untrusted excerpts so the Response agent can quote evidence
        # without us handing it the whole corpus.
        payload["snippets"] = review_snippets(reviews, limit=2)
        analyses[asin] = payload

    if failures:
        degraded.append("review_fetch_partial")
    if not analyses:
        return {
            "review_analyses": {},
            "trace": trace.finish(status="error", message="every review fetch failed"),
            "degraded": degraded or ["reviews_unavailable"],
        }

    trace.add(
        "tool_succeeded",
        data={
            "tool": "get_product_reviews",
            "products_analyzed": len(analyses),
            "reviews_read": reviews_read,
            "failures": failures,
            "quality_scores": {
                asin: payload["quality_score"] for asin, payload in analyses.items()
            },
        },
    )

    return {
        "review_analyses": analyses,
        "trace": trace.finish(message=f"reviewed {len(analyses)} products"),
        "degraded": degraded,
    }
