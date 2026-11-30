"""Comparison agent: shown or named products side by side, grounded in data."""

from __future__ import annotations

from agentic.agents import compare_agent
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import run_turn

SHOWN = [
    {"parent_asin": "A000000001", "title": "Cheap Tee", "historical_price": 12.0,
     "average_rating": 4.0, "rating_number": 50, "store": "S1"},
    {"parent_asin": "A000000002", "title": "Pricey Tee", "historical_price": 30.0,
     "average_rating": 4.6, "rating_number": 900, "store": "S2"},
    {"parent_asin": "A000000003", "title": "No Price Tee", "historical_price": None,
     "average_rating": None, "rating_number": None, "store": None},
]  # fmt: skip


def _review(i: int, rating: float, body: str) -> dict:
    return {"id": f"r{i}", "rating": rating, "title": "t", "body": body,
            "helpful_vote": 3, "verified_purchase": True, "review_timestamp": None,
            "parent_asin": "x"}  # fmt: skip


def _deps(catalog=None) -> AgentDeps:
    def get_reviews(asin: str, limit: int):
        good = asin == "A000000002"
        praise = "great fit and comfortable"
        rows = [
            _review(i, 5.0 if good else 3.0, praise if good else "sizing runs small")
            for i in range(6)
        ]
        return rows, 6

    return AgentDeps(
        search_catalog=catalog or (lambda q, c, n: ([], 0)),
        get_reviews=get_reviews,
    )


def _state(message: str, previous=None) -> dict:
    return {"run_id": "r", "message": message, "previous_candidates": previous or [], "trace": []}


def test_compare_two_by_position_marks_winners():
    out = compare_agent.run(_state("compare the first and second", SHOWN), _deps())
    comparison = out["comparison"]
    assert comparison["status"] == "ok"
    assert [p["title"] for p in comparison["products"]] == ["Cheap Tee", "Pricey Tee"]
    rows = {row["label"]: row for row in comparison["rows"]}
    assert rows["Price"]["best"] == 0  # cheapest
    assert rows["Rating"]["best"] == 1
    assert rows["Review quality"]["best"] == 1
    assert any("Trade-off" in note for note in comparison["notes"])


def test_missing_data_is_shown_not_invented():
    out = compare_agent.run(_state("compare these", SHOWN), _deps())
    comparison = out["comparison"]
    rows = {row["label"]: row for row in comparison["rows"]}
    assert rows["Price"]["values"][2] == compare_agent.MISSING
    assert rows["Rating"]["values"][2] == compare_agent.MISSING
    assert any("No price" in note for note in comparison["notes"])
    assert comparison["verdict"]["status"] == "needs_data"


def test_clear_verdict_names_the_better_value():
    out = compare_agent.run(_state("which is better?", SHOWN[:2]), _deps())
    comparison = out["comparison"]
    assert comparison["verdict"]["status"] in {"winner", "tie"}
    if comparison["verdict"]["status"] == "winner":
        assert "Based on price, rating, and review quality" in comparison["verdict"]["summary"]


def test_tied_verdict_asks_what_the_user_cares_about():
    tied = [
        {**SHOWN[0], "parent_asin": "T1", "title": "Same One"},
        {**SHOWN[0], "parent_asin": "T2", "title": "Same Two"},
    ]
    out = compare_agent.run(_state("which should I prefer?", tied), _deps())
    assert out["comparison"]["verdict"]["status"] == "tie"


def test_position_out_of_range_is_reported():
    out = compare_agent.run(_state("compare the first and ninth", SHOWN), _deps())
    assert out["comparison"]["status"] == "index_out_of_range"


def test_nothing_shown_and_no_names_asks_for_products():
    out = compare_agent.run(_state("compare them"), _deps())
    assert out["comparison"]["status"] == "nothing_shown"


def test_compare_by_name_uses_catalog_search():
    def catalog(query: str, constraints: dict, limit: int):
        return [SHOWN[0] if "cheap" in query.lower() else SHOWN[1]], 1

    out = compare_agent.run(_state("compare cheap tee vs pricey tee"), _deps(catalog))
    assert out["comparison"]["status"] == "ok"
    assert out["comparison"]["source"] == "named"


def test_unknown_named_products_report_not_found() -> None:
    def catalog(query: str, constraints: dict, limit: int):
        return [SHOWN[0]], 1

    out = compare_agent.run(
        _state("compare Nike Air Max 9000 vs Adidas Ultraboost"),
        _deps(catalog),
    )
    assert out["comparison"]["status"] == "not_found"
    assert "Nike Air Max 9000" in out["comparison"]["names_text"]
    assert "Adidas Ultraboost" in out["comparison"]["names_text"]


def test_partial_named_product_matches_title() -> None:
    def catalog(query: str, constraints: dict, limit: int):
        if "cheap" in query.lower():
            return [SHOWN[0]], 1
        return [SHOWN[1]], 1

    out = compare_agent.run(
        _state("compare Cheap vs Pricey Tee"),
        _deps(catalog),
    )
    assert out["comparison"]["status"] == "ok"


def test_named_lookup_catalog_down_is_unavailable() -> None:
    def catalog(query: str, constraints: dict, limit: int):
        raise RuntimeError("database down")

    out = compare_agent.run(
        _state("compare Cheap Tee vs Pricey Tee"),
        _deps(catalog),
    )
    assert out["comparison"]["status"] == "unavailable"


def test_comparison_runs_through_the_graph_without_catalog_search():
    calls: list[str] = []

    def catalog(query: str, constraints: dict, limit: int):
        calls.append(query)
        return [], 0

    state = run_turn(
        _deps(catalog),
        message="compare the first and second",
        session_id="s",
        user_id=None,
        history=[],
        previous_candidates=SHOWN,
    )
    assert state["route"] == "compare"
    assert calls == []  # compare must not trigger a catalog search
    assert "Based on price, rating, and review quality" in state["reply"]
    assert "better value" in state["reply"]
    assert "Lowest price" in state["reply"]
    nodes = {e["node"] for e in state["trace"]}
    assert "compare" in nodes and "budget" not in nodes and "catalog" not in nodes
