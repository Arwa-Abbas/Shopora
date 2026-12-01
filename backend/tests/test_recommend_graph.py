"""Graph wiring for the recommendation pipeline (Phase 6d).

The agentic properties under test: the Router activates only the agents a
query needs, the parallel branches merge without losing trace events, and the
ranked order survives to the end of the turn.
"""

import pytest

from agentic.agents import intent_rules, search_critic_agent
from agentic.prompts.loader import PromptLoadError, PromptSpec, load_all
from agentic.tools.names import TOOL_NAMES
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import run_turn
from agentic.workflows.state import CATALOG_ROUTES, RECOMMEND_ROUTES, ROUTES

CANDIDATES = [
    {
        "parent_asin": "P1",
        "title": "Trail Runner",
        "store": "RunCo",
        "historical_price": 45.0,
        "average_rating": 4.0,
        "rating_number": 1500,
    },
    {
        "parent_asin": "P2",
        "title": "Road Runner",
        "store": "RunCo",
        "historical_price": 45.0,
        "average_rating": 4.0,
        "rating_number": 4,
    },
]

REVIEWS = {
    # Same 4.0 stars. P1's reviews are helpful, verified and positive.
    "P1": (
        [
            {
                "id": "p1r1",
                "rating": 4.0,
                "title": "",
                "body": "Great quality, true to size and very comfortable",
                "helpful_vote": 40,
                "verified_purchase": True,
                "review_timestamp": None,
            },
            {
                "id": "p1r2",
                "rating": 4.0,
                "title": "",
                "body": "Well made and holds up, would buy again",
                "helpful_vote": 22,
                "verified_purchase": True,
                "review_timestamp": None,
            },
        ],
        1500,
    ),
    # P2's are thin, unverified and negative.
    "P2": (
        [
            {
                "id": "p2r1",
                "rating": 4.0,
                "title": "",
                "body": "Cheaply made, runs small and the seams frayed",
                "helpful_vote": 0,
                "verified_purchase": False,
                "review_timestamp": None,
            }
        ],
        4,
    ),
}


def _deps(**overrides) -> tuple[AgentDeps, dict[str, int]]:
    """Build deps plus a call counter. AgentDeps is frozen, so the counter is
    returned alongside rather than attached to it."""
    calls: dict[str, int] = {"catalog": 0, "reviews": 0}

    def search(query, constraints, limit):
        calls["catalog"] += 1
        return list(CANDIDATES), len(CANDIDATES)

    def reviews(asin, limit):
        calls["reviews"] += 1
        return REVIEWS.get(asin, ([], 0))

    return AgentDeps(search_catalog=search, get_reviews=reviews, **overrides), calls


def _agents(state) -> set[str]:
    return {event["agent"] for event in state["trace"]}


def _nodes(state) -> set[str]:
    return {event["node"] for event in state["trace"]}


# -- routing -----------------------------------------------------------------


def test_recommend_is_a_registered_route_needing_catalog_and_ranking() -> None:
    assert "recommend" in ROUTES
    assert "recommend" in CATALOG_ROUTES
    assert "recommend" in RECOMMEND_ROUTES
    # The narrower set is the point: plain search must not trigger the fan-out.
    assert "search" in CATALOG_ROUTES
    assert "search" not in RECOMMEND_ROUTES


@pytest.mark.parametrize(
    "message",
    [
        "which running shoes should i buy",
        "recommend running shoes under $50",
        "what do you suggest for running shoes",
        "best value running shoes",
    ],
)
def test_recommendation_intent_is_classified(message: str) -> None:
    assert intent_rules.classify(message).route == "recommend"


@pytest.mark.parametrize(
    "message",
    ["show me running shoes", "running shoes under $50", "top rated running shoes"],
)
def test_plain_search_is_not_promoted_to_recommend(message: str) -> None:
    """'top rated shoes' is a rating filter, not a request to be chosen for."""
    assert intent_rules.classify(message).route == "search"


def test_recommendation_intent_without_a_product_asks_first() -> None:
    assert intent_rules.classify("what do you recommend?").route == "clarify"


def test_recommendation_follow_up_keeps_its_intent() -> None:
    history = [{"role": "user", "content": "running shoes under $60"}]
    decision = intent_rules.classify_with_history("which of those is best value", history)
    assert decision.route == "recommend"
    assert "running" in decision.search_query


# -- conditional agent activation -------------------------------------------


def test_recommend_route_activates_the_whole_pipeline() -> None:
    deps, calls = _deps()
    state = run_turn(deps, message="which running shoes should i buy", session_id="s1")

    assert state["route"] == "recommend"
    assert _agents(state) >= {
        "ShoppingGraph",
        "RouterAgent",
        "CatalogAgent",
        "BudgetAgent",
        "ReviewAgent",
        "RecommendationAgent",
        "ResponseAgent",
    }
    assert state["budget_assessment"]
    assert state["review_analyses"]
    assert state["ranked_candidates"]


@pytest.mark.parametrize(
    "message",
    [
        "which running shoes should i buy",
        "recommend running shoes under $50",
        "find me a dress to recommend",
    ],
)
def test_every_recommend_turn_traces_budget_and_review(message: str) -> None:
    state = run_turn(_deps()[0], message=message, session_id="recommend-trace")

    assert state["route"] == "recommend"
    nodes = _nodes(state)
    assert {"budget", "review", "recommendation"} <= nodes


def test_search_route_skips_budget_review_and_ranking() -> None:
    """The cheap path stays cheap: no review reads, no ranking."""
    deps, calls = _deps()
    state = run_turn(deps, message="show me running shoes", session_id="s1")

    assert state["route"] == "search"
    assert "BudgetAgent" not in _agents(state)
    assert "ReviewAgent" not in _agents(state)
    assert "RecommendationAgent" not in _agents(state)
    assert calls["reviews"] == 0
    assert calls["catalog"] == 1


def test_non_catalog_routes_still_touch_nothing() -> None:
    deps, calls = _deps()
    state = run_turn(deps, message="hello there", session_id="s1")
    assert state["route"] == "smalltalk"
    assert calls["catalog"] == 0
    assert calls["reviews"] == 0
    assert _nodes(state) == {"graph", "router", "response"}


# -- parallel branches -------------------------------------------------------


def test_parallel_branches_both_land_in_one_trace_with_one_run_id() -> None:
    state = run_turn(_deps()[0], message="which running shoes should i buy", session_id="s1")

    run_ids = {event["run_id"] for event in state["trace"]}
    assert len(run_ids) == 1

    # Both concurrent branches kept their events; neither clobbered the other.
    nodes = _nodes(state)
    assert {"budget", "review", "recommendation"} <= nodes
    budget_events = [e for e in state["trace"] if e["node"] == "budget"]
    review_events = [e for e in state["trace"] if e["node"] == "review"]
    assert budget_events and review_events
    assert all(e["event_type"] == "node_started" for e in [budget_events[0], review_events[0]])
    assert budget_events[-1]["event_type"] == "node_completed"
    assert review_events[-1]["event_type"] == "node_completed"


def test_trace_is_ordered_start_to_completion() -> None:
    state = run_turn(_deps()[0], message="which running shoes should i buy", session_id="s1")
    assert state["trace"][0]["event_type"] == "run_started"
    assert state["trace"][-1]["event_type"] == "run_completed"
    assert state["trace"][-1]["data"]["route"] == "recommend"
    assert state["trace"][-1]["data"]["ranked"] >= 1


# -- the end-to-end behaviour that matters ----------------------------------


def test_review_quality_decides_the_order_of_equally_rated_products() -> None:
    """Both products are 4.0 at the same price; the better-reviewed one leads."""
    state = run_turn(_deps()[0], message="which running shoes should i buy", session_id="s1")

    order = [item["parent_asin"] for item in state["ranked_candidates"]]
    assert order[0] == "P1"
    analyses = state["review_analyses"]
    assert analyses["P1"]["quality_score"] > analyses["P2"]["quality_score"]
    assert state["reply"]


def test_hard_budget_constraint_removes_candidates_before_ranking() -> None:
    state = run_turn(_deps()[0], message="recommend running shoes under $20", session_id="s1")
    assert state["constraints"]["max_price"] == 20.0
    assert state["ranked_candidates"] == []
    excluded = state["recommendations"]["excluded"]
    assert {entry["reason"] for entry in excluded} == {"over_budget"}


def test_reply_for_the_recommend_route_is_the_grounded_explanation() -> None:
    state = run_turn(_deps()[0], message="which running shoes should i buy", session_id="s1")
    assert state["reply"] == state["recommendations"]["explanation"]


def test_pipeline_survives_a_review_tool_failure() -> None:
    def boom(asin, limit):
        raise RuntimeError("reviews offline")

    deps = AgentDeps(search_catalog=lambda *_: (list(CANDIDATES), 2), get_reviews=boom)
    state = run_turn(deps, message="which running shoes should i buy", session_id="s1")

    # Ranking still happens, review quality scores neutrally, and we say so.
    assert state["ranked_candidates"]
    assert state["degraded"]
    assert all("no_review_evidence" in item["labels"] for item in state["ranked_candidates"])


# -- prompt/tool contract ----------------------------------------------------


def test_every_prompt_only_grants_tools_that_exist() -> None:
    for name, spec in load_all().items():
        unknown = set(spec.allowed_tools) - set(TOOL_NAMES)
        assert not unknown, f"{name} grants unknown tools: {unknown}"


def test_a_prompt_granting_an_unknown_tool_fails_validation() -> None:
    with pytest.raises(PromptLoadError):
        from agentic.prompts.loader import load_prompt

        load_prompt("definitely_missing_prompt")

    with pytest.raises(ValueError, match="unknown tool"):
        PromptSpec(
            name="x",
            version="1.0.0",
            system_prompt="x",
            allowed_tools=["drop_database"],
        )


def test_recommendation_and_review_prompts_are_versioned() -> None:
    prompts = load_all()
    assert {"recommendation", "review_summary"} <= set(prompts)
    assert prompts["recommendation"].version
    assert prompts["router"].version == "1.7.0"


@pytest.fixture(autouse=True)
def _single_attempt_search(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about routing, not the retry loop (see test_search_critic.py)."""
    monkeypatch.setattr(search_critic_agent, "MIN_RESULTS", 1)
