"""Deterministic routing and constraint extraction.

These run with no LLM, no network and no database, so routing accuracy stays
reproducible and can be measured in the evaluation phase.
"""

import pytest

from agentic.agents.intent_rules import (
    build_search_query,
    classify,
    classify_with_history,
    extract_constraints,
)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("find summer dresses under $40 with good sizing reviews", "search"),
        ("black running shoes", "search"),
        ("compare the first two", "compare"),
        ("which is better", "compare"),
        ("add option 2 to my cart", "cart"),
        ("show cart", "cart"),
        ("hello", "smalltalk"),
        ("", "clarify"),
        ("hmm", "clarify"),
    ],
)
def test_routes_are_classified(message: str, expected: str) -> None:
    assert classify(message).route == expected


def test_budget_and_rating_constraints_are_extracted() -> None:
    constraints = extract_constraints("summer dresses under $40 with good reviews")
    assert constraints["max_price"] == 40.0
    assert constraints["min_rating"] == 4.0


def test_between_sets_both_price_bounds_in_order() -> None:
    constraints = extract_constraints("jackets between $80 and 30 dollars")
    assert constraints["min_price"] == 30.0
    assert constraints["max_price"] == 80.0


def test_explicit_star_rating_is_preferred_over_the_default() -> None:
    assert extract_constraints("sneakers 4.5 stars or more")["min_rating"] == 4.5


def test_no_constraints_are_invented() -> None:
    assert extract_constraints("black running shoes") == {"category_hint": "shoes"}


def test_search_query_drops_budget_and_rating_noise() -> None:
    query = build_search_query("find me summer dresses under $40 with good reviews")
    assert "40" not in query
    assert "under" not in query
    assert "summer" in query and "dresses" in query


def test_cart_intent_beats_product_words() -> None:
    # "add these shoes to my cart" mentions a product but is a cart action.
    assert classify("add these shoes to my cart").route == "cart"


@pytest.mark.parametrize(
    "message",
    [
        "what are my favourite colors",
        "what size do I wear",
        "what's my budget",
    ],
)
def test_stored_preference_questions_use_remember_route(message: str) -> None:
    assert classify(message).route == "remember"


def test_search_decision_carries_query_and_constraints() -> None:
    decision = classify("running shoes under 60")
    assert decision.route == "search"
    assert "shoes" in decision.search_query
    assert decision.constraints["max_price"] == 60.0


def test_elliptical_follow_up_reuses_previous_search() -> None:
    history = [
        {"role": "user", "content": "running shoes under 60"},
        {"role": "assistant", "content": "Here are five options.", "route": "search"},
    ]

    decision = classify_with_history("show me cheaper ones", history)

    assert decision.route == "search"
    assert decision.search_query == "running shoes"
    assert decision.constraints["max_price"] == 60.0


@pytest.mark.parametrize(
    ("message", "sort"),
    [
        ("cheaper ones", "price_asc"),
        ("lower price please", "price_asc"),
        ("more expensive", "price_desc"),
        ("higher rating please", "rating_desc"),
        ("best rated", "rating_desc"),
        ("thanks", None),
    ],
)
def test_result_refinement_phrases_are_not_smalltalk(message: str, sort: str | None) -> None:
    from agentic.agents.intent_rules import extract_refinement

    assert extract_refinement(message) == sort
    if sort is not None:
        assert classify(message).route == "search"
