"""Deterministic budget evaluation (Phase 6b)."""

from agentic.agents import budget_agent
from agentic.analysis.budget import (
    BELOW_MINIMUM,
    DATASET_CURRENCY,
    NO_BUDGET,
    OVER_BUDGET,
    PRICE_UNKNOWN,
    WITHIN_BUDGET,
    assess_budget,
)
from agentic.tools.registry import AgentDeps


def _candidate(asin: str, price: float | None, rating: float | None = 4.0) -> dict:
    return {
        "parent_asin": asin,
        "historical_price": price,
        "average_rating": rating,
        "price_unknown": price is None,
    }


def test_candidates_are_classified_against_the_ceiling() -> None:
    assessment = assess_budget(
        [_candidate("A", 30.0), _candidate("B", 80.0), _candidate("C", None)],
        {"max_price": 50.0},
    )
    assert assessment.candidates["A"].flag == WITHIN_BUDGET
    assert assessment.candidates["B"].flag == OVER_BUDGET
    assert assessment.candidates["C"].flag == PRICE_UNKNOWN
    assert assessment.eligible_count == 1
    assert assessment.over_budget_count == 1
    assert assessment.price_unknown_count == 1


def test_remaining_budget_and_gap_are_exact() -> None:
    assessment = assess_budget(
        [_candidate("A", 42.50), _candidate("B", 61.25)], {"max_price": 50.0}
    )
    assert assessment.candidates["A"].remaining_budget == 7.50
    assert assessment.candidates["A"].budget_gap is None
    assert assessment.candidates["B"].budget_gap == 11.25
    assert assessment.candidates["B"].remaining_budget is None


def test_unknown_price_is_never_treated_as_free_or_eligible() -> None:
    assessment = assess_budget([_candidate("A", None)], {"max_price": 50.0})
    entry = assessment.candidates["A"]
    assert entry.price is None
    assert entry.flag == PRICE_UNKNOWN
    assert entry.eligible is False
    assert entry.affordability == 0.0
    assert entry.remaining_budget is None and entry.budget_gap is None
    assert any("cannot be confirmed within budget" in note for note in assessment.notes)


def test_unknown_price_candidates_are_not_dropped() -> None:
    assessment = assess_budget(
        [_candidate("A", 10.0), _candidate("B", None)], {"max_price": 50.0}
    )
    assert set(assessment.candidates) == {"A", "B"}


def test_below_a_stated_minimum_is_its_own_flag() -> None:
    assessment = assess_budget([_candidate("A", 5.0)], {"min_price": 20.0})
    assert assessment.candidates["A"].flag == BELOW_MINIMUM
    assert assessment.candidates["A"].eligible is False


def test_without_a_budget_affordability_is_relative_to_the_set() -> None:
    assessment = assess_budget(
        [_candidate("CHEAP", 10.0), _candidate("MID", 55.0), _candidate("DEAR", 100.0)], {}
    )
    assert assessment.candidates["CHEAP"].flag == NO_BUDGET
    assert assessment.candidates["CHEAP"].affordability == 1.0
    assert assessment.candidates["DEAR"].affordability == 0.0
    assert 0.0 < assessment.candidates["MID"].affordability < 1.0
    assert any("No budget was stated" in note for note in assessment.notes)


def test_affordability_is_budget_headroom_when_a_ceiling_exists() -> None:
    assessment = assess_budget([_candidate("A", 20.0)], {"max_price": 100.0})
    # $20 of a $100 budget leaves 80% unspent.
    assert assessment.candidates["A"].affordability == 0.8


def test_value_for_money_is_dollars_per_star() -> None:
    assessment = assess_budget([_candidate("A", 40.0, rating=4.0)], {})
    assert assessment.candidates["A"].price_per_rating_point == 10.0


def test_value_signal_is_none_without_a_rating() -> None:
    assessment = assess_budget([_candidate("A", 40.0, rating=None)], {})
    assert assessment.candidates["A"].price_per_rating_point is None


def test_price_spread_is_summarised() -> None:
    assessment = assess_budget(
        [_candidate("A", 10.0), _candidate("B", 20.0), _candidate("C", 60.0)], {}
    )
    assert assessment.cheapest_price == 10.0
    assert assessment.most_expensive_price == 60.0
    assert assessment.median_price == 20.0


def test_prices_are_labelled_historical_and_never_converted() -> None:
    payload = assess_budget([_candidate("A", 10.0)], {}).to_dict()
    assert payload["currency"] == DATASET_CURRENCY
    assert "historical" in payload["price_basis"]
    assert payload["candidates"]["A"]["price"] == 10.0  # unchanged, no conversion
    assert any("not live offers" in note for note in payload["notes"])


# -- the agent node ----------------------------------------------------------


def _deps() -> AgentDeps:
    return AgentDeps(search_catalog=lambda *_: ([], 0))


def test_budget_agent_writes_assessment_and_traces() -> None:
    state = {
        "run_id": "r1",
        "candidates": [_candidate("A", 30.0), _candidate("B", 90.0)],
        "constraints": {"max_price": 50.0},
    }
    result = budget_agent.run(state, _deps())
    payload = result["budget_assessment"]
    assert payload["eligible_count"] == 1
    assert payload["candidates"]["B"]["flag"] == OVER_BUDGET
    assert "budget_assessed" in [event["event_type"] for event in result["trace"]]


def test_budget_agent_reports_when_nothing_fits_the_budget() -> None:
    state = {
        "run_id": "r1",
        "candidates": [_candidate("A", 200.0)],
        "constraints": {"max_price": 50.0},
    }
    result = budget_agent.run(state, _deps())
    assert "no_candidate_within_budget" in result["degraded"]
    assert any("cheapest" in note for note in result["budget_assessment"]["notes"])


def test_budget_agent_is_a_noop_without_candidates() -> None:
    result = budget_agent.run({"run_id": "r1", "candidates": []}, _deps())
    assert result["budget_assessment"] == {}
    assert result["trace"][-1]["event_type"] == "node_completed"
