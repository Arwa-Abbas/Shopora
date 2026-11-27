"""Live web discovery: cleaning of results, the catalog-or-web question, and the agent."""

from __future__ import annotations

from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver

from agentic.agents import router_agent, web_agent
from agentic.tools import web_tools
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import run_turn

TEXT = [
    {
        "title": "Red Maxi Dress - $39.99",
        "href": "https://www.shop.example/p/red-maxi",
        "body": "Free shipping",
    },
    {"title": "Red dresses on Wikipedia", "href": "https://en.wikipedia.org/wiki/Red", "body": ""},
    {"title": "Scarlet Gown", "href": "javascript:alert(1)", "body": ""},
    {
        "title": "Red Maxi Dress - $39.99",
        "href": "https://www.shop.example/p/red-maxi#reviews",
        "body": "",
    },
    {
        "title": "Crimson Cocktail Dress",
        "href": "https://store.test/crimson",
        "body": "Now $1,250.00 only",
    },
]
IMAGES = [
    {
        "title": "x",
        "url": "https://shop.example/p/red-maxi",
        "thumbnail": "https://img.example/a.jpg",
    }
]


def test_results_are_cleaned_deduplicated_and_safe() -> None:
    cards = web_tools.normalize(TEXT, IMAGES, limit=8)
    assert [c["store"] for c in cards] == ["shop.example", "store.test"]
    first = cards[0]
    assert first["price"] == 39.99 and first["image_url"] == "https://img.example/a.jpg"
    assert cards[1]["price"] == 1250.0 and cards[1]["image_url"] is None
    assert all(c["url"].startswith("https://") for c in cards)


def test_prices_are_only_taken_from_a_dollar_amount() -> None:
    assert web_tools.parse_price("Sale 25% off") is None
    assert web_tools.parse_price("", "from $9.50") == 9.5


def _deps(search=None, **kw: Any) -> AgentDeps:
    return AgentDeps(search_catalog=lambda *a: ([{"parent_asin": "A1", "title": "Red dress"}], 1),
                     search_web=search, **kw)  # fmt: skip


def _turn(message: str, deps: AgentDeps, history=None) -> dict[str, Any]:
    return run_turn(deps, message=message, session_id="s", user_id=None,
                    checkpointer=MemorySaver(), history=history)  # fmt: skip


def test_a_plain_search_asks_where_to_look_and_touches_nothing() -> None:
    calls: list = []
    state = _turn("find me red dresses", _deps(lambda q, n: calls.append(q) or []))
    assert state["route"] == "ask_source" and not calls and not state.get("candidates")
    labels = [c["label"] for c in state["choices"]]
    assert labels == ["Search Amazon dataset catalog", "Search live web stores"]
    assert "red dresses" in state["choices"][0]["message"]
    assert state["reply"] == "Where should I search for **red dresses**?"


def test_each_choice_is_answered_from_its_own_source() -> None:
    searched: list[str] = []

    def web(query: str, limit: int) -> list[dict[str, Any]]:
        searched.append(query)
        return [{"title": "Red Maxi", "url": "https://shop.example/p", "store": "shop.example",
                 "image_url": None, "price": 39.99, "snippet": ""}]  # fmt: skip

    deps = _deps(web)
    live = _turn("find me red dresses on the web", deps)
    assert live["route"] == "web" and searched == ["red dresses"]
    assert live["web_results"][0]["store"] == "shop.example" and "shop.example" in live["reply"]
    assert live["ranked_candidates"][0]["url"] == "https://shop.example/p"

    searched.clear()
    catalog = _turn("find me red dresses from the catalog", deps)
    assert catalog["route"] == "search" and not searched and catalog["candidates"]


def test_without_web_search_a_plain_search_goes_straight_to_the_catalog() -> None:
    state = _turn("find me red dresses", _deps(None))
    assert state["route"] == "search" and state["candidates"]


def test_a_follow_up_keeps_the_source_already_chosen() -> None:
    history = [
        {"role": "user", "content": "red dresses on the web"},
        {"role": "assistant", "route": "web", "content": "I searched the web"},
    ]
    web = lambda q, n: []  # noqa: E731
    assert _turn("any cheaper ones", _deps(web), history)["route"] == "web"
    history[1]["route"] = "search"
    assert _turn("any cheaper ones", _deps(web), history)["route"] == "search"


def _listing(name, price=None, rating=None, count=None):
    return {
        "title": name, "url": f"https://{name}.test/p", "store": f"{name}.test", "image_url": None,
        "price": price, "rating": rating, "rating_number": count, "snippet": "",
    }  # fmt: skip


def test_web_results_go_through_the_budget_and_recommendation_agents() -> None:
    listings = [
        _listing("cheap", 20.0, 4.8, 900),
        _listing("pricey", 90.0, 4.9, 900),
        _listing("unpriced", None, 4.7, 400),
        _listing("unrated", 30.0),
        _listing("weak", 25.0, 2.1, 300),
    ]
    state = _turn("find me a dress under 40 dollars on the web", _deps(lambda q, n: listings))
    assert state["route"] == "web"
    ranked = [c["store"] for c in state["ranked_candidates"]]
    assert "pricey.test" not in ranked  # over budget: removed by the Budget agent's verdict
    assert {"unpriced.test", "unrated.test"} <= set(ranked)  # not shown is not "too expensive"
    assert ranked.index("cheap.test") < ranked.index("weak.test")  # rating counts
    agents = {e["agent"] for e in state["trace"]}
    assert {"WebDiscoveryAgent", "BudgetAgent", "RecommendationAgent"} <= agents
    assert "ReviewAgent" not in agents
    assert "1 more were left out" in state["reply"] and "under $40" in state["reply"]
    labels = {c["store"]: c["labels"] for c in state["ranked_candidates"]}
    assert "price_unknown" in labels["unpriced.test"]
    assert "no_review_evidence" in labels["unrated.test"]


def test_ratings_and_article_pages_are_read_from_snippets() -> None:
    assert web_tools.parse_rating("Rated 4.6 out of 5 stars (1,204 reviews)") == (4.6, 1204)
    assert web_tools.parse_rating("Great dresses") == (None, None)
    assert web_tools.parse_rating("9/5 stars") == (None, None)
    rows = [
        {"title": "18 Best Places to Buy Wedding Dresses Online of 2026", "href": "https://x.test/a"},
        {"title": "Wedding Dress", "href": "https://www.brides.com/shop"},
        {"title": "Lace Wedding Dress", "href": "https://bridal.test/lace",
         "body": "4.5 stars 80 reviews $89"},
    ]  # fmt: skip
    cards = web_tools.normalize(rows, [], 8)
    assert [c["store"] for c in cards] == ["bridal.test"]
    assert (cards[0]["rating"], cards[0]["rating_number"], cards[0]["price"]) == (4.5, 80, 89.0)


def test_nothing_fitting_the_limits_says_so_instead_of_listing_everything() -> None:
    web = lambda q, n: [_listing("a", 50.0, 4.0, 10)]  # noqa: E731
    state = _turn("dresses under 10 dollars on the web", _deps(web))
    assert not state["ranked_candidates"] and "none fit" in state["reply"]


@pytest.mark.parametrize(
    ("error", "status"), [("down", "failed"), ("not installed", "unavailable")]
)
def test_a_failing_search_degrades_instead_of_breaking_the_turn(error, status) -> None:
    def web(query, limit):
        raise web_tools.WebSearchError(error)

    out = web_agent.run({"run_id": "r", "search_query": "dress"}, _deps(web))
    assert out["web_status"] == status and out["candidates"] == [] and out["degraded"]
    assert (
        web_agent.run({"run_id": "r", "search_query": "x"}, _deps(None))["web_status"]
        == "unavailable"
    )


def test_router_asks_with_a_model_that_returns_search() -> None:
    class Model:
        model = "fake"

        def generate_json(self, **_: Any):
            return {
                "route": "search",
                "search_query": "red dresses",
                "constraints": {},
                "rationale": "x",
            }

    deps = AgentDeps(
        search_catalog=lambda *a: ([], 0), provider=Model(), search_web=lambda q, n: []
    )
    out = router_agent.run({"run_id": "r", "message": "find me red dresses", "history": []}, deps)
    assert out["route"] == "ask_source" and len(out["choices"]) == 2


def test_follow_up_after_a_ranked_recommendation_stays_on_the_catalog():
    """ "cheaper ones" after a catalog recommendation must not ask the source question again."""
    from agentic.tools.registry import AgentDeps
    from agentic.workflows.shopping import run_turn

    deps = AgentDeps(
        search_catalog=lambda query, constraints, limit: ([], 0),
        search_web=lambda query, limit: [],
    )
    history = [
        {"role": "user", "content": "which sneakers should I buy from the catalog?", "route": None},
        {"role": "assistant", "content": "Here are picks.", "route": "recommend"},
    ]
    state = run_turn(deps, message="cheaper ones", session_id="s", history=history)
    assert state["route"] == "search"
    assert not state.get("choices")
