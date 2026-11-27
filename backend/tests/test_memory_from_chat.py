"""Remembering preferences stated in chat: rules, the Memory agent and the routed graph."""

from __future__ import annotations

import pytest

from agentic.memory import MemoryTools
from agentic.memory import extract as memory_rules
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import run_turn


@pytest.mark.parametrize(
    ("message", "key", "value"),
    [
        ("I wear size M", "sizes", ["M"]),
        ("I'm a size large", "sizes", ["L"]),
        ("my size is 9", "sizes", ["9"]),
        ("my budget is usually $80", "max_price", 80.0),
        ("I usually spend under $50", "max_price", 50.0),
        ("I hate polyester", "avoid", ["polyester"]),
        ("I love black and navy", "colors", ["black", "navy"]),
        ("my style is minimalist", "style_notes", "minimalist"),
        ("remember that I wear size XL", "sizes", ["XL"]),
    ],
)
def test_statements_become_whitelisted_preferences(message, key, value) -> None:
    found = {s.key: s.value for s in memory_rules.extract(message)}
    assert found[key] == value


@pytest.mark.parametrize(
    "message",
    [
        "find me a red dress under $40",
        "I need size M jeans",
        "show me sneakers I would love",
        "which size should I get?",
        "add the first one to my cart",
        "hello there",
    ],
)
def test_requests_are_never_stored_as_preferences(message) -> None:
    assert memory_rules.extract(message) == []


def test_forget_statements_target_one_key_or_everything() -> None:
    assert [(s.key, s.forget) for s in memory_rules.extract("forget my sizes")] == [("sizes", True)]
    everything = memory_rules.extract("forget everything")
    assert {s.key for s in everything} >= {"sizes", "max_price", "avoid"}


class FakeMemory:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def tools(self) -> MemoryTools:
        def remember(user_id, key, value):
            if isinstance(value, list):
                current = self.rows.setdefault(user_id, {}).get(key, [])
                value = [*current, *[v for v in value if v not in current]]
            self.rows.setdefault(user_id, {})[key] = value
            return value

        def forget(user_id, key):
            return self.rows.get(user_id, {}).pop(key, None) is not None

        return MemoryTools(
            get=lambda user_id: dict(self.rows.get(user_id, {})), remember=remember, forget=forget
        )


def _turn(message, memory: FakeMemory | None, user_id: str | None = "u1"):
    searches: list[str] = []

    def catalog(query, constraints, limit):
        searches.append(query)
        return [], 0

    deps = AgentDeps(search_catalog=catalog, memory=memory.tools() if memory else None)
    state = run_turn(deps, message=message, session_id="s", user_id=user_id, history=[])
    return state, searches


def test_size_statement_is_saved_without_a_catalog_search() -> None:
    memory = FakeMemory()
    state, searches = _turn("I wear size M", memory)
    assert state["route"] == "remember"
    assert searches == []
    assert memory.rows["u1"]["sizes"] == ["M"]
    assert "size: M" in state["reply"]
    assert {e["node"] for e in state["trace"]} >= {"router", "memory_update", "response"}


def test_sizes_accumulate_and_forget_removes_them() -> None:
    memory = FakeMemory()
    _turn("I wear size M", memory)
    _turn("I'm a size L", memory)
    assert memory.rows["u1"]["sizes"] == ["M", "L"]
    state, _ = _turn("forget my sizes", memory)
    assert "sizes" not in memory.rows["u1"]
    assert state["route"] == "remember"


def test_budget_statement_is_saved_and_explained() -> None:
    memory = FakeMemory()
    state, _ = _turn("my budget is usually $80", memory)
    assert memory.rows["u1"]["max_price"] == 80.0
    assert "future searches" in state["reply"]


def test_anonymous_user_is_asked_to_sign_in_and_nothing_is_stored() -> None:
    memory = FakeMemory()
    state, _ = _turn("I wear size M", None, user_id=None)
    assert state["route"] == "remember"
    assert "Sign in" in state["reply"]
    assert memory.rows == {}


def test_a_request_with_a_preference_in_it_still_searches() -> None:
    memory = FakeMemory()
    state, searches = _turn("find me size M jeans under $40", memory)
    assert state["route"] != "remember"
    assert searches
    assert memory.rows == {}
