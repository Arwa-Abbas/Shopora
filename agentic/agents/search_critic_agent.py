"""Search critic: judge the catalog results and, when they are poor, try again.

This is the self-correction loop. After every catalog search the critic checks whether the
shopper got enough candidates. If not, and retries remain, it relaxes the search one step and
sends the run back to the catalog agent; otherwise the run moves on. Each attempt shows up in
the trace as an observation ("2 results, below 3"), a decision ("dropping 'pastel'") and the
next search, so the reason-act-observe cycle is visible.

What may be relaxed is deliberately narrow. The wording of the query and a minimum-rating
floor can loosen, because those are how we interpret the request. The price range and the
store never move: they are hard limits the shopper set. Every relaxation is recorded in
``search_relaxations`` and the reply must say so, so a looser search is never passed off as
an exact match. There is no LLM here, which keeps the loop deterministic and testable.
"""

from __future__ import annotations

from typing import Any

from agentic.observability.trace import NodeTrace
from agentic.workflows.state import ShoppingState

NODE = "search_critic"
AGENT = "SearchCritic"

#: Fewer candidates than this counts as a poor result worth another attempt.
MIN_RESULTS = 3
#: Upper bound on extra searches, so the loop always ends.
MAX_RETRIES = 3
#: A rating floor is never loosened below this.
RATING_FLOOR = 3.0

_FILLER = frozenset({"a", "an", "the", "for", "with", "in", "on", "of", "and", "to", "my", "some"})


def _words(query: str) -> list[str]:
    return query.split()


def plan_relaxation(
    query: str, constraints: dict[str, Any]
) -> tuple[str, dict[str, Any], str] | None:
    """The next, slightly looser search, or None when nothing more can be relaxed.

    Order: drop the leading word of the query (usually a modifier such as a colour), then
    lower a minimum rating toward the floor. ``max_price``, ``min_price`` and ``store`` are
    never touched.
    """
    words = _words(query)
    if len(words) > 1:
        dropped, rest = words[0], words[1:]
        while len(rest) > 1 and rest[0].lower() in _FILLER:
            rest = rest[1:]
        return " ".join(rest), dict(constraints), f'dropped "{dropped}" from the search'
    rating = constraints.get("min_rating")
    if isinstance(rating, int | float) and rating > RATING_FLOOR:
        lowered = max(RATING_FLOOR, float(rating) - 1.0)
        return (
            query,
            {**constraints, "min_rating": lowered},
            f"lowered the minimum rating from {rating:g} to {lowered:g}",
        )
    return None


def run(state: ShoppingState) -> dict[str, Any]:
    """Critic node: evaluate the latest results and decide whether to search again."""
    trace = NodeTrace(run_id=state.get("run_id", ""), node=NODE, agent=AGENT)
    found = len(state.get("candidates", []) or [])
    attempts = int(state.get("search_attempts", 0) or 0)
    trace.add(
        "critique",
        data={"results": found, "needed": MIN_RESULTS, "retries_used": attempts},
        message=f"{found} result(s), need {MIN_RESULTS}",
    )

    update: dict[str, Any] = {"search_retry": False, "search_last_found": found}
    if found == 0:
        update["trace"] = trace.finish(message="no catalog results; not retrying")
        return update
    if found >= MIN_RESULTS:
        update["trace"] = trace.finish(message="results are good enough")
        return update
    if "catalog_unavailable" in (state.get("degraded") or []):
        update["trace"] = trace.finish(message="catalog unavailable; not retrying")
        return update
    last = state.get("search_last_found")
    if attempts and found > 0 and last is not None and found <= last:
        update["trace"] = trace.finish(message="looser search found nothing more; stopping")
        return update
    if attempts >= MAX_RETRIES:
        update["trace"] = trace.finish(message="retry limit reached; using what was found")
        return update

    query_now, constraints_now = effective_search(state)
    plan = plan_relaxation(query_now, constraints_now)
    if plan is None:
        update["trace"] = trace.finish(message="nothing left to relax; using what was found")
        return update

    query, constraints, note = plan
    trace.add(
        "decision",
        data={"action": "retry_search", "query": query, "constraints": constraints},
        message=note,
    )
    update.update(
        search_retry=True,
        search_attempts=attempts + 1,
        search_override={"query": query, "constraints": constraints},
        search_relaxations=[*(state.get("search_relaxations") or []), note],
        trace=trace.finish(message=f"retrying: {note}"),
    )
    return update


def needs_critique(state: ShoppingState) -> bool:
    """Whether the critic should run for this catalog result."""
    found = len(state.get("candidates", []) or [])
    if found == 0:
        return False
    if found >= MIN_RESULTS:
        return False
    if "catalog_unavailable" in (state.get("degraded") or []):
        return False

    attempts = int(state.get("search_attempts", 0) or 0)
    last = state.get("search_last_found")
    if attempts and found > 0 and last is not None and found <= last:
        return False
    if attempts >= MAX_RETRIES:
        return False

    query, constraints = effective_search(state)
    return plan_relaxation(query, constraints) is not None


def effective_search(state: ShoppingState) -> tuple[str, dict[str, Any]]:
    """The query and constraints the catalog should use now.

    ``search_query`` and ``constraints`` stay exactly as the Router set them (what the shopper
    asked for); a loosened retry lives in ``search_override`` next to them.
    """
    override = state.get("search_override")
    if override:
        return override["query"], dict(override["constraints"])
    query = state.get("search_query", "") or state.get("message", "")
    return query, dict(state.get("constraints", {}) or {})


def relaxation_note(state: ShoppingState) -> str:
    """One sentence for the reply, or an empty string when the search was not loosened."""
    steps = state.get("search_relaxations") or []
    if not steps:
        return ""
    return "There were few exact matches, so I loosened the search: " + "; ".join(steps) + "."
