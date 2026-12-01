"""The self-correcting search loop: critique poor results, loosen, retry, disclose."""

from typing import Any

from agentic.agents.search_critic_agent import plan_relaxation
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import run_turn


def _item(n: int) -> dict[str, Any]:
    return {
        "parent_asin": f"P{n}",
        "title": f"Dress {n}",
        "store": "Shop",
        "historical_price": 20.0,
        "average_rating": 4.5,
        "rating_number": 100,
    }


def _deps(needs_words: int, found: int = 4):
    """A catalog that only returns results once the query is short enough."""
    seen: list[tuple[str, dict[str, Any]]] = []

    def search(query, constraints, limit):
        seen.append((query, dict(constraints)))
        ok = len(query.split()) <= needs_words
        items = [_item(i) for i in range(found)] if ok else []
        return items, len(items)

    return AgentDeps(search_catalog=search, provider=None, max_results=8), seen


def test_plan_relaxation_never_touches_price_or_store() -> None:
    constraints = {"max_price": 50.0, "min_price": 20.0, "store": "Nike"}
    plan = plan_relaxation("pastel summer dress", constraints)
    assert plan is not None
    query, loosened, note = plan
    assert query == "summer dress" and loosened == constraints and "pastel" in note
    assert plan_relaxation("dress", constraints) is None


def test_plan_relaxation_lowers_a_rating_floor_only_to_the_limit() -> None:
    first = plan_relaxation("dress", {"min_rating": 4.5})
    assert first is not None and first[1]["min_rating"] == 3.5
    last = plan_relaxation("dress", {"min_rating": 3.5})
    assert last is not None and last[1]["min_rating"] == 3.0
    assert plan_relaxation("dress", {"min_rating": 3.0}) is None


def test_poor_results_trigger_a_looser_retry_and_the_reply_says_so() -> None:
    seen = []

    def search(query, constraints, limit):
        seen.append((query, dict(constraints)))
        if len(seen) == 1:
            items = [_item(1)]
        else:
            items = [_item(i) for i in range(4)]
        return items, len(items)

    deps = AgentDeps(search_catalog=search, provider=None, max_results=8)
    state = run_turn(deps, message="show me pastel summer dress under $50", session_id="c1")
    assert len(seen) > 1 and seen[-1][0] == "summer dress"
    assert state["search_query"] == "pastel summer dress"  # the request itself is untouched
    assert all(c.get("max_price") == seen[0][1].get("max_price") for _, c in seen)
    assert state["candidates"] and state["search_relaxations"]
    assert "loosened the search" in state["reply"]
    types = [e["event_type"] for e in state["trace"]]
    assert "critique" in types and "decision" in types


def test_good_results_are_not_retried() -> None:
    deps, seen = _deps(needs_words=9)
    state = run_turn(deps, message="show me pastel summer dress", session_id="c2")
    assert len(seen) == 1
    assert not state.get("search_relaxations")
    assert "loosened" not in state["reply"]
    assert "SearchCritic" not in {event["agent"] for event in state["trace"]}


def test_retries_are_bounded_and_failure_is_reported_honestly() -> None:
    deps, seen = _deps(needs_words=0, found=0)
    state = run_turn(deps, message="show me very long pastel summer maxi dress", session_id="c3")
    assert len(seen) == 1
    assert state["candidates"] == []
    assert 'anything called "very long pastel summer maxi dress"' in state["reply"]
    assert "search the web" in state["reply"]
    assert "try different wording" not in state["reply"].lower()


def test_a_broken_catalog_is_not_retried() -> None:
    calls = []

    def exploding(query, constraints, limit):
        calls.append(query)
        raise RuntimeError("database gone")

    state = run_turn(
        AgentDeps(search_catalog=exploding, provider=None), message="red dress", session_id="c4"
    )
    assert len(calls) == 1 and "catalog_unavailable" in state["degraded"]
