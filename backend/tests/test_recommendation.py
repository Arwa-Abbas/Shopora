"""Deterministic top-k ranking and the Recommendation agent (Phase 6c)."""

from agentic.agents import recommendation_agent
from agentic.analysis.budget import assess_budget
from agentic.analysis.ranking import (
    DEFAULT_WEIGHTS,
    EXCLUDED_BELOW_MIN_RATING,
    EXCLUDED_OVER_BUDGET,
    EXCLUDED_PRICE_UNKNOWN,
    rank_candidates,
)
from agentic.models.base import LLMError, LLMResult
from agentic.tools.registry import AgentDeps


def _candidate(asin: str, price=None, rating=4.0, ratings=100, title=None) -> dict:
    return {
        "parent_asin": asin,
        "title": title or f"Product {asin}",
        "store": "TestStore",
        "main_category": "AMAZON FASHION",
        "historical_price": price,
        "average_rating": rating,
        "rating_number": ratings,
    }


def _review_analysis(quality: float, confidence: float = 0.9, **extra) -> dict:
    payload = {
        "quality_score": quality,
        "confidence": confidence,
        "evidence_refs": ["r1", "r2"],
        "pros": [],
        "cons": [],
        "caveats": [],
        "sampled_reviews": 10,
        "total_reviews": 100,
        "bayesian_rating": 4.0,
    }
    payload.update(extra)
    return payload


def _rank(candidates, constraints=None, reviews=None, **kwargs):
    constraints = constraints or {}
    budget = assess_budget(candidates, constraints).to_dict()
    return rank_candidates(
        candidates=candidates,
        budget_assessment=budget,
        review_analyses=reviews or {},
        constraints=constraints,
        **kwargs,
    )


# -- hard constraints come first --------------------------------------------


def test_over_budget_is_excluded_however_good_its_reviews() -> None:
    """The decisive safety property: a soft score cannot buy its way in."""
    result = _rank(
        [_candidate("CHEAP", 30.0), _candidate("DEAR", 500.0)],
        {"max_price": 50.0},
        reviews={
            "DEAR": _review_analysis(1.0),  # perfect reviews
            "CHEAP": _review_analysis(0.1),  # poor reviews
        },
    )
    ranked = [item.parent_asin for item in result.candidates]
    assert "DEAR" not in ranked
    assert ranked == ["CHEAP"]
    assert any(
        entry["reason"] == EXCLUDED_OVER_BUDGET and entry["parent_asin"] == "DEAR"
        for entry in result.excluded
    )


def test_below_min_rating_is_excluded() -> None:
    result = _rank(
        [_candidate("GOOD", 20.0, rating=4.6), _candidate("BAD", 20.0, rating=2.0)],
        {"min_rating": 4.0},
    )
    assert [item.parent_asin for item in result.candidates] == ["GOOD"]
    assert result.excluded[0]["reason"] == EXCLUDED_BELOW_MIN_RATING


def test_missing_rating_fails_a_stated_minimum_rating_filter() -> None:
    result = _rank(
        [_candidate("UNRATED", 20.0, rating=None)],
        {"min_rating": 4.0},
    )
    assert result.candidates == []
    assert result.excluded[0]["reason"] == EXCLUDED_BELOW_MIN_RATING
    assert "no rating" in result.excluded[0]["detail"]


def test_unknown_price_is_excluded_only_when_a_budget_is_hard() -> None:
    with_budget = _rank([_candidate("U", None)], {"max_price": 50.0})
    assert with_budget.candidates == []
    assert with_budget.excluded[0]["reason"] == EXCLUDED_PRICE_UNKNOWN

    without_budget = _rank([_candidate("U", None)], {})
    assert [item.parent_asin for item in without_budget.candidates] == ["U"]
    assert "price_unknown" in without_budget.candidates[0].labels


# -- review quality drives order -------------------------------------------


def test_review_quality_breaks_a_tie_between_equal_candidates() -> None:
    candidates = [_candidate("A", 40.0), _candidate("B", 40.0)]
    result = _rank(
        candidates,
        {},
        reviews={"A": _review_analysis(0.30), "B": _review_analysis(0.95)},
    )
    assert [item.parent_asin for item in result.candidates] == ["B", "A"]


def test_better_reviews_can_overcome_a_lower_retrieval_position() -> None:
    """B is retrieved second but has far better review evidence."""
    result = _rank(
        [_candidate("A", 40.0), _candidate("B", 40.0)],
        {},
        reviews={"A": _review_analysis(0.05), "B": _review_analysis(1.0)},
    )
    assert result.candidates[0].parent_asin == "B"


def test_missing_review_evidence_scores_neutrally_and_is_labelled() -> None:
    result = _rank([_candidate("A", 40.0)], {}, reviews={})
    item = result.candidates[0]
    assert item.score_components["review_quality"] == 0.5
    assert "no_review_evidence" in item.labels
    assert any("no review evidence" in reason for reason in item.reasons)


def test_aggregate_rating_without_review_text_is_neutral_and_labelled() -> None:
    result = _rank(
        [_candidate("A", 40.0, rating=4.8)],
        {},
        reviews={
            "A": _review_analysis(
                0.5,
                0.4,
                sampled_reviews=0,
                total_reviews=0,
                aggregate_rating=4.8,
            )
        },
    )
    item = result.candidates[0]
    assert item.score_components["review_quality"] == 0.5
    assert "no_review_evidence" in item.labels


def test_review_quality_is_the_documented_tie_breaker() -> None:
    candidates = [_candidate("A", 40.0), _candidate("B", 40.0)]
    result = _rank(
        candidates,
        {},
        reviews={
            "A": _review_analysis(0.0, confidence=0.9),
            "B": _review_analysis(1.0, confidence=0.9),
        },
    )
    assert [item.parent_asin for item in result.candidates] == ["B", "A"]


def test_low_review_confidence_is_labelled() -> None:
    result = _rank([_candidate("A", 40.0)], {}, reviews={"A": _review_analysis(0.8, 0.2)})
    assert "low_review_confidence" in result.candidates[0].labels


# -- score shape and determinism -------------------------------------------


def test_every_pick_exposes_all_four_score_components() -> None:
    result = _rank([_candidate("A", 40.0)], {}, reviews={"A": _review_analysis(0.8)})
    components = result.candidates[0].score_components
    assert set(components) == {
        "relevance",
        "review_quality",
        "affordability",
        "preference_match",
    }
    assert all(0.0 <= value <= 1.0 for value in components.values())
    assert 0.0 <= result.candidates[0].score <= 1.0


def test_weights_are_recorded_and_sum_to_one() -> None:
    assert abs(DEFAULT_WEIGHTS.total() - 1.0) < 1e-9
    result = _rank([_candidate("A", 40.0)], {})
    assert result.weights == DEFAULT_WEIGHTS.to_dict()
    assert result.sort_method == "weighted_deterministic_v1"


def test_ranking_is_stable_across_repeated_runs() -> None:
    candidates = [_candidate(a, 40.0) for a in ("A", "B", "C", "D")]
    reviews = {a: _review_analysis(0.5) for a in ("A", "B", "C", "D")}
    first = [i.parent_asin for i in _rank(candidates, {}, reviews=reviews).candidates]
    second = [i.parent_asin for i in _rank(candidates, {}, reviews=reviews).candidates]
    assert first == second


def test_top_k_is_respected() -> None:
    candidates = [_candidate(f"P{i}", 10.0 + i) for i in range(10)]
    result = _rank(candidates, {}, top_k=3)
    assert len(result.candidates) == 3


def test_evidence_refs_are_carried_onto_each_pick() -> None:
    result = _rank([_candidate("A", 40.0)], {}, reviews={"A": _review_analysis(0.8)})
    assert result.candidates[0].evidence_refs == ["r1", "r2"]


def test_preferences_outrank_query_hints_and_avoidance_zeroes_the_match() -> None:
    liked = _rank(
        [_candidate("A", 40.0, title="Nike Running Shoes")],
        {},
        preferences={"categories": ["running shoes"]},
    )
    assert liked.candidates[0].score_components["preference_match"] == 1.0

    avoided = _rank(
        [_candidate("A", 40.0, title="Nike Running Shoes")],
        {},
        preferences={"avoid": ["nike"]},
    )
    assert avoided.candidates[0].score_components["preference_match"] == 0.0


def test_nothing_satisfying_the_constraints_is_reported_not_faked() -> None:
    result = _rank([_candidate("A", 500.0)], {"max_price": 10.0})
    assert result.candidates == []
    assert any("No candidate satisfied" in note for note in result.notes)


# -- the agent node ----------------------------------------------------------


class _Provider:
    name = "fake"
    model = "fake-model"

    def __init__(self, text="LLM explanation", fail=False):
        self._text = text
        self._fail = fail
        self.calls = 0

    def generate_text(self, **kwargs) -> LLMResult:
        self.calls += 1
        if self._fail:
            raise LLMError("provider down")
        return LLMResult(text=self._text, provider=self.name, model=self.model)

    def generate_json(self, **kwargs) -> dict:
        raise LLMError("not used")


def _state(candidates, constraints=None, reviews=None) -> dict:
    budget = assess_budget(candidates, constraints or {}).to_dict()
    return {
        "run_id": "r1",
        "message": "running shoes",
        "search_query": "running shoes",
        "candidates": candidates,
        "constraints": constraints or {},
        "budget_assessment": budget,
        "review_analyses": reviews or {},
    }


def test_agent_ranks_traces_and_explains_without_a_provider() -> None:
    # Equal prices so affordability ties and review quality is the only mover.
    state = _state(
        [_candidate("A", 40.0), _candidate("B", 40.0)],
        reviews={"A": _review_analysis(0.2), "B": _review_analysis(0.9)},
    )
    result = recommendation_agent.run(state, AgentDeps(search_catalog=lambda *_: ([], 0)))

    payload = result["recommendations"]
    assert [c["parent_asin"] for c in payload["candidates"]] == ["B", "A"]
    assert result["ranked_candidates"][0]["parent_asin"] == "B"
    assert payload["explanation"].startswith("Top 2 picks:")
    assert "historical" in payload["data_freshness"]
    events = [event["event_type"] for event in result["trace"]]
    assert "recommendation_ranked" in events


def test_agent_uses_the_llm_only_for_the_explanation_never_the_order() -> None:
    state = _state(
        [_candidate("A", 40.0), _candidate("B", 40.0)],
        reviews={"A": _review_analysis(0.1), "B": _review_analysis(0.95)},
    )
    provider = _Provider(text="B first because reviewers praise durability.")
    deps = AgentDeps(search_catalog=lambda *_: ([], 0), provider=provider)
    result = recommendation_agent.run(state, deps)

    assert provider.calls == 1
    assert result["recommendations"]["explanation"].startswith("B first because")
    # Order still comes from the deterministic ranking, not the prose.
    assert [c["parent_asin"] for c in result["recommendations"]["candidates"]] == ["B", "A"]


def test_agent_degrades_to_a_deterministic_explanation_on_provider_failure() -> None:
    state = _state([_candidate("A", 30.0)], reviews={"A": _review_analysis(0.8)})
    deps = AgentDeps(search_catalog=lambda *_: ([], 0), provider=_Provider(fail=True))
    result = recommendation_agent.run(state, deps)

    assert "recommendation_llm_fallback" in result["degraded"]
    assert result["recommendations"]["explanation"].startswith("Top 1 picks:")
    assert any(event["status"] == "degraded" for event in result["trace"])


def test_agent_is_a_noop_without_candidates() -> None:
    result = recommendation_agent.run(
        {"run_id": "r1", "candidates": []}, AgentDeps(search_catalog=lambda *_: ([], 0))
    )
    assert result["recommendations"] == {}


def test_agent_does_not_call_the_llm_when_everything_was_excluded() -> None:
    state = _state([_candidate("A", 900.0)], constraints={"max_price": 10.0})
    provider = _Provider()
    deps = AgentDeps(search_catalog=lambda *_: ([], 0), provider=provider)
    result = recommendation_agent.run(state, deps)
    assert provider.calls == 0
    assert "satisfied every requirement" in result["recommendations"]["explanation"]


def test_review_quality_is_weighted_not_absolute() -> None:
    """Honest limit of the model: review quality is one component of four.

    A product that is cheaper AND more relevant can still outrank one with
    better reviews. Review quality decides ties and close calls; it does not
    override the combined weight of the other signals. Pinned so the trade-off
    is a documented choice rather than a surprise.
    """
    result = _rank(
        [_candidate("CHEAP_RELEVANT", 30.0), _candidate("DEAR_LOVED", 40.0)],
        {},
        reviews={
            "CHEAP_RELEVANT": _review_analysis(0.1),
            "DEAR_LOVED": _review_analysis(0.95),
        },
    )
    assert result.candidates[0].parent_asin == "CHEAP_RELEVANT"
    # ...but with relevance and price held equal, reviews flip the order.
    tied = _rank(
        [_candidate("A", 40.0), _candidate("B", 40.0)],
        {},
        reviews={"A": _review_analysis(0.1), "B": _review_analysis(0.95)},
    )
    assert tied.candidates[0].parent_asin == "B"
