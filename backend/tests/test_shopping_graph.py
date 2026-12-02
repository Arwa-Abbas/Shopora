"""End-to-end graph behaviour with injected fakes.

Dependency injection lets these exercise real LangGraph execution, real
routing and real trace emission without a database, a provider or a network.
"""

from contextlib import contextmanager
from typing import Any

import pytest

from agentic.agents import router_agent, search_critic_agent
from agentic.models.base import LLMError, LLMResult
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import run_turn

PRODUCTS = [
    {
        "parent_asin": "B01",
        "title": "Breathable running shoe",
        "store": "Example Brand",
        "main_category": "Shoes",
        "historical_price": 39.99,
        "average_rating": 4.4,
        "rating_number": 210,
        "image_url": None,
        "source": "test",
        "score": 1.0,
        "price_unknown": False,
        "match_reasons": ["historical price 39.99 is within budget"],
    }
]


def fake_search(found: list[dict[str, Any]] | None = None):
    calls: list[tuple[str, dict[str, Any], int]] = []

    def _search(query: str, constraints: dict[str, Any], limit: int):
        calls.append((query, constraints, limit))
        rows = PRODUCTS if found is None else found
        return list(rows), len(rows)

    _search.calls = calls  # type: ignore[attr-defined]
    return _search


def deps_without_llm(found: list[dict[str, Any]] | None = None) -> AgentDeps:
    return AgentDeps(search_catalog=fake_search(found), provider=None, max_results=5)


class StubProvider:
    """Minimal LLMProvider double."""

    name = "stub"
    model = "stub-model"

    def __init__(self, json_payload=None, text="Generated reply.", fail=False):
        self.json_payload = json_payload
        self.text = text
        self.fail = fail
        self.json_calls = 0
        self.text_calls = 0

    def generate_json(self, *, system, user, schema, temperature, max_output_tokens):
        self.json_calls += 1
        if self.fail:
            raise LLMError("provider down")
        return self.json_payload

    def generate_text(self, *, system, user, temperature, max_output_tokens):
        self.text_calls += 1
        if self.fail:
            raise LLMError("provider down")
        return LLMResult(text=self.text, provider=self.name, model=self.model)


def event_types(state) -> list[str]:
    return [event["event_type"] for event in state["trace"]]


# -- routing -----------------------------------------------------------------


def test_search_route_calls_catalog_and_returns_grounded_candidates() -> None:
    search = fake_search()
    deps = AgentDeps(search_catalog=search, provider=None, max_results=5)

    state = run_turn(deps, message="running shoes under $40", session_id="s1")

    assert state["route"] == "search"
    assert [c["parent_asin"] for c in state["candidates"]] == ["B01"]
    assert state["constraints"]["max_price"] == 40.0
    # The catalog tool received structured constraints, not raw text.
    query, constraints, limit = search.calls[0]  # type: ignore[attr-defined]
    assert constraints["max_price"] == 40.0
    assert limit == 5
    assert "40" not in query


def test_cheaper_refinement_sorts_previous_candidates_without_catalog() -> None:
    calls: list[str] = []

    def search(query: str, constraints: dict[str, Any], limit: int):
        calls.append(query)
        return [dict(PRODUCTS[0])], 1

    previous = [
        {**PRODUCTS[0], "parent_asin": "expensive", "title": "Expensive shoe", "historical_price": 90.0},
        {**PRODUCTS[0], "parent_asin": "cheap", "title": "Cheap shoe", "historical_price": 30.0},
    ]
    deps = AgentDeps(search_catalog=search, provider=None, max_results=5)
    state = run_turn(
        deps,
        message="cheaper ones",
        session_id="refine-cheaper",
        previous_candidates=previous,
    )

    assert calls == []
    assert state["route"] == "search"
    assert [item["parent_asin"] for item in state["candidates"]] == ["cheap", "expensive"]
    assert "previous results" in state["reply"].lower()


def test_higher_rating_refinement_sorts_previous_candidates_without_catalog() -> None:
    calls: list[str] = []
    previous = [
        {**PRODUCTS[0], "parent_asin": "low", "average_rating": 3.5},
        {**PRODUCTS[0], "parent_asin": "high", "average_rating": 4.8},
        {**PRODUCTS[0], "parent_asin": "unknown", "average_rating": None},
    ]
    deps = AgentDeps(
        search_catalog=lambda *_: calls.append("called") or ([], 0),
        provider=None,
    )
    state = run_turn(
        deps,
        message="higher rating please",
        session_id="refine-rating",
        previous_candidates=previous,
    )

    assert calls == []
    assert [item["parent_asin"] for item in state["candidates"]] == ["high", "low"]


def test_more_expensive_refinement_sorts_previous_candidates_descending() -> None:
    previous = [
        {**PRODUCTS[0], "parent_asin": "low", "historical_price": 20.0},
        {**PRODUCTS[0], "parent_asin": "high", "historical_price": 80.0},
    ]
    deps = AgentDeps(
        search_catalog=lambda *_: (_ for _ in()).throw(AssertionError("catalog called")),
        provider=None,
    )
    state = run_turn(
        deps,
        message="more expensive",
        session_id="refine-expensive",
        previous_candidates=previous,
    )

    assert [item["parent_asin"] for item in state["candidates"]] == ["high", "low"]


def test_refinement_with_no_usable_previous_values_says_nothing_matched() -> None:
    previous = [
        {**PRODUCTS[0], "parent_asin": "unknown", "historical_price": None, "price_unknown": True},
    ]
    deps = AgentDeps(
        search_catalog=lambda *_: (_ for _ in()).throw(AssertionError("catalog called")),
        provider=None,
    )
    state = run_turn(
        deps,
        message="cheaper ones",
        session_id="refine-empty",
        previous_candidates=previous,
    )

    assert state["candidates"] == []
    assert "nothing in the previous results matched" in state["reply"].lower()
    assert "search again" in state["reply"].lower()


def test_refinement_without_previous_candidates_falls_back_to_catalog() -> None:
    calls: list[str] = []
    deps = AgentDeps(
        search_catalog=lambda query, *_: calls.append(query) or ([dict(PRODUCTS[0])], 1),
        provider=None,
    )
    state = run_turn(
        deps,
        message="cheaper ones",
        session_id="refine-fallback",
        history=[
            {"role": "user", "content": "running shoes"},
            {"role": "assistant", "content": "Here are options.", "route": "search"},
        ],
    )

    assert calls
    assert "no previous results" in state["reply"].lower()


def test_cart_route_skips_the_catalog_entirely() -> None:
    search = fake_search()
    deps = AgentDeps(search_catalog=search, provider=None, max_results=5)

    state = run_turn(deps, message="add option 2 to my cart", session_id="s2")

    assert state["route"] == "cart"
    assert search.calls == []  # type: ignore[attr-defined]
    assert not state.get("candidates")
    # Anonymous sessions have no cart, so the agent says so rather than pretending.
    assert "sign in" in state["reply"].lower()
    assert not state.get("pending_approval")


def test_clarify_route_asks_instead_of_searching() -> None:
    search = fake_search()
    deps = AgentDeps(search_catalog=search, provider=None, max_results=5)

    state = run_turn(deps, message="hmm", session_id="s3")

    assert state["route"] == "clarify"
    assert search.calls == []  # type: ignore[attr-defined]
    assert "looking for" in state["reply"].lower()


def test_preference_question_reads_memory_without_catalog_or_web() -> None:
    catalog_calls: list[str] = []
    web_calls: list[str] = []

    def search(query: str, constraints: dict[str, Any], limit: int) -> tuple[list[dict[str, Any]], int]:
        catalog_calls.append(query)
        return [], 0

    def search_web(query: str, limit: int) -> list[dict[str, Any]]:
        web_calls.append(query)
        return []

    from agentic.memory.store import MemoryTools

    memory = MemoryTools(
        get=lambda _user_id: {"colors": ["black", "navy"]},
        remember=lambda _user_id, _key, value: value,
        forget=lambda _user_id, _key: True,
    )
    deps = AgentDeps(
        search_catalog=search,
        search_web=search_web,
        memory=memory,
        provider=None,
        max_results=5,
    )

    state = run_turn(
        deps,
        message="what are my favourite colors",
        session_id="memory-read",
        user_id="u1",
    )

    assert state["route"] == "remember"
    assert catalog_calls == []
    assert web_calls == []
    assert "black" in state["reply"]
    assert "navy" in state["reply"]


# -- grounding ---------------------------------------------------------------


def test_no_matches_reply_suggests_relaxing_a_stated_constraint() -> None:
    state = run_turn(deps_without_llm(found=[]), message="gold boots under $5", session_id="s4")
    assert state["candidates"] == []
    assert "gold boots" in state["reply"].lower()
    assert "catalog" in state["reply"].lower()
    assert "search the web" in state["reply"].lower()
    assert "try different wording" not in state["reply"].lower()


def test_named_product_zero_results_bypasses_source_choice_and_names_the_query() -> None:
    search = fake_search(found=[])
    state = run_turn(
        AgentDeps(
            search_catalog=search,
            provider=None,
            max_results=5,
            search_web=lambda _query, _limit: [],
        ),
        message="show me sneakers zorbonix",
        session_id="zorbonix",
    )
    assert state["route"] == "search"
    assert state["choices"] == []
    assert "zorbonix" in state["reply"].lower()
    assert "couldn't find" in state["reply"].lower()
    assert "search the web" in state["reply"].lower()


def test_reply_never_invents_a_price_when_the_dataset_lacks_one() -> None:
    priceless = [{**PRODUCTS[0], "historical_price": None, "price_unknown": True}]
    state = run_turn(deps_without_llm(found=priceless), message="running shoes", session_id="s5")
    assert "$" not in state["reply"]
    assert "price unknown" in state["reply"].lower()


# -- tracing -----------------------------------------------------------------


def test_trace_covers_the_whole_run_with_a_single_run_id() -> None:
    state = run_turn(deps_without_llm(), message="running shoes", session_id="s6")
    types = event_types(state)

    assert types[0] == "run_started"
    assert types[-1] == "run_completed"
    for required in ("router_decision", "tool_called", "tool_succeeded", "node_completed"):
        assert required in types
    assert {event["run_id"] for event in state["trace"]} == {state["run_id"]}
    assert {"router", "catalog", "response"} <= {e["node"] for e in state["trace"]}


def test_catalog_tool_failure_degrades_instead_of_raising() -> None:
    def exploding(query, constraints, limit):
        raise RuntimeError("database gone")

    state = run_turn(
        AgentDeps(search_catalog=exploding, provider=None), message="shoes", session_id="s7"
    )

    assert state["candidates"] == []
    assert "catalog_unavailable" in state["degraded"]
    assert "tool_failed" in event_types(state)
    assert state["reply"]  # the user still gets an answer


# -- provider integration ----------------------------------------------------


def test_router_uses_the_llm_decision_when_a_provider_is_configured() -> None:
    provider = StubProvider(
        json_payload={
            "route": "search",
            "search_query": "linen shirt",
            "constraints": {"max_price": 25},
            "rationale": "user wants shirts",
        }
    )
    search = fake_search()
    deps = AgentDeps(search_catalog=search, provider=provider, max_results=5)

    state = run_turn(deps, message="something light for summer", session_id="s8")

    assert provider.json_calls == 1
    assert state["search_query"] == "linen shirt"
    assert state["constraints"]["max_price"] == 25
    assert state["reply"] == "Generated reply."
    assert "llm_succeeded" in event_types(state)


@pytest.mark.parametrize(
    ("message", "expected_route"),
    [
        ("show me sneakers", "search"),
        ("add this to my cart", "cart"),
    ],
)
def test_router_skips_llm_for_clear_intents(message: str, expected_route: str) -> None:
    provider = StubProvider(
        json_payload={
            "route": "recommend",
            "search_query": "shoes",
            "constraints": {},
            "rationale": "unused",
        }
    )
    out = router_agent.run(
        {"run_id": "clear-intent", "message": message, "history": []},
        AgentDeps(search_catalog=fake_search(), provider=provider),
    )

    assert provider.json_calls == 0
    assert out["route"] == expected_route


def test_run_turn_wraps_provider_trace_with_chat_context() -> None:
    provider = StubProvider()
    observed = {}

    @contextmanager
    def trace_turn(**kwargs):
        observed["context"] = kwargs
        yield "root-observation"

    def update_trace_turn_output(observation, state):
        observed["output"] = (observation, state.get("reply"), state.get("route"))

    provider.trace_turn = trace_turn
    provider.update_trace_turn_output = update_trace_turn_output
    state = run_turn(
        AgentDeps(search_catalog=fake_search(), provider=provider),
        message="show me sneakers",
        session_id="trace-session",
        user_id="trace-user",
        run_id="trace-run",
    )

    assert observed["context"] == {
        "run_id": "trace-run",
        "session_id": "trace-session",
        "user_id": "trace-user",
        "message": "show me sneakers",
    }
    assert observed["output"] == ("root-observation", "Generated reply.", "search")
    assert state["route"] == "search"


def test_model_product_label_does_not_become_an_exact_category_filter() -> None:
    provider = StubProvider(
        json_payload={
            "route": "search",
            "search_query": "running shoes",
            "constraints": {"category": "running shoes", "max_price": 60, "min_rating": 4},
            "rationale": "user wants well rated running shoes",
        }
    )
    search = fake_search()
    state = run_turn(
        AgentDeps(search_catalog=search, provider=provider),
        message="I need something",
        session_id="category-regression",
    )

    assert state["route"] == "search"
    assert state["constraints"] == {"max_price": 60.0, "min_rating": 4.0}
    assert search.calls[0][1] == state["constraints"]  # type: ignore[attr-defined]


def test_provider_failure_falls_back_to_deterministic_routing() -> None:
    provider = StubProvider(fail=True)
    deps = AgentDeps(search_catalog=fake_search(), provider=provider, max_results=5)

    state = run_turn(deps, message="what should I look for", session_id="s9")

    assert state["route"] == "clarify"  # rules still routed it
    assert "router_llm_fallback" in state["degraded"]
    assert "llm_failed" in event_types(state)
    assert state["reply"]


@pytest.mark.parametrize(
    "payload",
    [
        {"route": "teleport", "search_query": "x", "rationale": ""},
        {"route": "search", "search_query": "", "rationale": ""},
        {
            "route": "search",
            "search_query": "a",
            "constraints": {"min_price": 90, "max_price": 10},
            "rationale": "",
        },
    ],
)
def test_unusable_llm_output_never_passes_silently(payload) -> None:
    """Bad model output is either rejected or repaired, but always recorded."""
    provider = StubProvider(json_payload=payload)
    deps = AgentDeps(search_catalog=fake_search(), provider=provider, max_results=5)

    state = run_turn(deps, message="what should I look for", session_id="s10")

    assert state["degraded"], "unusable router output was accepted without a marker"
    assert set(state["degraded"]) & {"router_llm_fallback", "router_llm_repaired"}
    assert state["route"] in ("search", "clarify")
    assert state["reply"]


@pytest.fixture(autouse=True)
def _single_attempt_search(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about routing, not the retry loop (see test_search_critic.py)."""
    monkeypatch.setattr(search_critic_agent, "MIN_RESULTS", 1)
