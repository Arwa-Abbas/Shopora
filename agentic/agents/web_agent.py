"""Web discovery agent: find products on live websites and hand them to the same analysis
agents the catalog uses.

It runs when the Router picks the ``web`` route: the shopper asked for the web, online stores
or live results, or picked "live web" when asked where to look. It never reads a result page
and never calls a model: the cards are what the search returned after cleaning, so a hostile
page cannot steer the assistant.

What it hands on is deliberately in the catalog's own shape (``candidates`` keyed by an id),
so the **Budget agent** and the **Recommendation agent** run on web results unchanged. The only
review evidence a web search offers is a star rating quoted in a snippet, so this agent turns
that (when present) into a cautious review signal and marks everything else "no review
evidence"; the Review agent proper needs review text, which a search result does not have.
"""

from __future__ import annotations

import hashlib
from typing import Any

from agentic.observability.trace import NodeTrace
from agentic.tools.registry import AgentDeps
from agentic.tools.web_tools import WebSearchError
from agentic.workflows.state import ShoppingState

NODE = "web_discovery"
AGENT = "WebDiscoveryAgent"

#: A rating from a snippet is weak evidence, so it is pulled toward a typical store average
#: in proportion to how few ratings back it (a Bayesian average).
PRIOR_MEAN = 3.8
PRIOR_WEIGHT = 10


def web_id(url: str) -> str:
    return "web:" + hashlib.sha1(url.encode()).hexdigest()[:10]  # noqa: S324 - not a secret


def _signal(rating: float | None, count: int | None) -> dict[str, Any] | None:
    """A review signal from a quoted star rating, or ``None`` when there is no rating."""
    if rating is None:
        return None
    n = count or 0
    smoothed = (n * rating + PRIOR_WEIGHT * PRIOR_MEAN) / (n + PRIOR_WEIGHT)
    caveat = "Rating quoted in a web search snippet; no review text was read."
    if not count:
        caveat += " The number of ratings was not shown."
    return {
        "quality_score": round(max(0.0, min(1.0, (smoothed - 1) / 4)), 4),
        "confidence": round(n / (n + 25), 4),
        "aggregate_rating": rating,
        "total_reviews": n,
        "sampled_reviews": 0,
        "pros": [],
        "cons": [],
        "themes": [],
        "caveats": [caveat],
        "evidence_refs": [],
    }


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    trace = NodeTrace(run_id=state.get("run_id", ""), node=NODE, agent=AGENT)
    query = (state.get("search_query") or state.get("message") or "").strip()
    limit = deps.max_results

    def failed(status: str, message: str) -> dict[str, Any]:
        return {
            "candidates": [],
            "candidate_total": 0,
            "web_results": [],
            "web_status": status,
            "trace": trace.finish(status="error", message=message),
            "degraded": ["web_search_failed" if status == "failed" else "web_search_unavailable"],
        }

    if deps.search_web is None:
        trace.add("tool_failed", status="degraded", message="web search is not enabled")
        return failed("unavailable", "web search unavailable")

    trace.add("tool_called", data={"tool": "search_web", "query": query, "limit": limit})
    try:
        found = deps.search_web(query, limit)
    except WebSearchError as exc:
        trace.add("tool_failed", status="error", message=str(exc), data={"tool": "search_web"})
        return failed(
            "unavailable" if "not installed" in str(exc) else "failed", "web search failed"
        )

    candidates: list[dict[str, Any]] = []
    analyses: dict[str, Any] = {}
    for item in found:
        asin = web_id(item["url"])
        candidates.append(
            {
                "parent_asin": asin,
                "title": item["title"],
                "store": item["store"],
                "main_category": None,
                "historical_price": item.get("price"),
                "average_rating": item.get("rating"),
                "rating_number": item.get("rating_number"),
                "image_url": item.get("image_url"),
                "source": "web",
                "url": item["url"],
                "snippet": item.get("snippet", ""),
            }
        )
        signal = _signal(item.get("rating"), item.get("rating_number"))
        if signal:
            analyses[asin] = signal

    trace.add(
        "tool_succeeded",
        data={
            "tool": "search_web",
            "returned": len(found),
            "with_price": sum(1 for c in candidates if c["historical_price"] is not None),
            "with_rating": len(analyses),
        },
    )
    return {
        "candidates": candidates,
        "candidate_total": len(candidates),
        "web_results": found,
        "web_status": "ok" if candidates else "empty",
        "review_analyses": analyses,
        "trace": trace.finish(message=f"{len(candidates)} web results"),
    }
