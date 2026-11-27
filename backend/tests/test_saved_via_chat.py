"""Saving, unsaving and listing saved items from the chat, and the model-assisted reading."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from agentic.agents import cart_agent
from agentic.models.base import LLMError
from agentic.tools.cart_tools import CartTools
from agentic.tools.registry import AgentDeps

SHOWN = [
    {"parent_asin": "A1", "title": "Trail runner", "historical_price": 59.99},
    {"parent_asin": "A2", "title": "Road racer", "historical_price": 79.5},
    {"parent_asin": "A3", "title": "Track spike", "historical_price": 49.0},
]


class FakeProvider:
    model = "fake"

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls = 0

    def generate_json(self, **_: Any) -> Any:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _deps(saved: dict[str, dict], provider: FakeProvider | None = None) -> AgentDeps:
    def save(_user, asin):
        item = next(c for c in SHOWN if c["parent_asin"] == asin)
        saved[asin] = {**item}
        return saved[asin]

    tools = CartTools(
        view=lambda _u: {"items": [], "item_count": 0, "total_historical_price": 0},
        prepare=lambda *a, **k: ({}, ""),
        commit=lambda *a: {},
        cancel=lambda *a: None,
        save=save,
        unsave=lambda _u, asin: saved.pop(asin, None),
        saved=lambda _u: list(saved.values()),
    )
    return AgentDeps(search_catalog=lambda *a: ([], 0), provider=provider, cart=tools)


def _say(message: str, saved: dict, history=None, provider=None) -> dict[str, Any]:
    state = {
        "run_id": "r1",
        "message": message,
        "user_id": "u1",
        "previous_candidates": SHOWN,
        "history": history or [],
    }
    update = cart_agent.prepare(state, _deps(saved, provider))
    return {
        "outcome": update["cart_outcome"],
        "reply": cart_agent.cart_reply(update["cart_outcome"]),
    }


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("save the first one", {"A1"}),
        ("save all", {"A1", "A2", "A3"}),
        ("save the first and third", {"A1", "A3"}),
        ("save the first two", {"A1", "A2"}),
        ("add all items u recomemnded for runnign shoes in saved items", {"A1", "A2", "A3"}),
    ],
)
def test_save_resolves_one_several_or_all(message, expected) -> None:
    saved: dict[str, dict] = {}
    result = _say(message, saved)
    assert result["outcome"]["kind"] == "saved" and set(saved) == expected
    assert "Open **Saved**" in result["reply"]


def test_saving_twice_is_reported_not_duplicated() -> None:
    saved: dict[str, dict] = {}
    _say("save the first one", saved)
    again = _say("save the first one", saved)
    assert again["outcome"]["already"] == ["Trail runner"] and len(saved) == 1


def test_a_bare_selection_answers_a_save_question() -> None:
    saved: dict[str, dict] = {}
    history = [
        {"role": "user", "content": "save some of these"},
        {"role": "assistant", "content": "Which one do you mean? Say a number."},
    ]
    result = _say("first second and third", saved, history=history)
    assert result["outcome"]["kind"] == "saved" and set(saved) == {"A1", "A2", "A3"}


def test_unsave_and_view_saved() -> None:
    saved: dict[str, dict] = {}
    _say("save all", saved)
    assert "Trail runner" in _say("show my saved items", saved)["reply"]
    removed = _say("remove the second one from saved", saved)
    assert removed["outcome"]["removed"] == ["Road racer"] and "A2" not in saved
    assert _say("remove all from saved", saved)["outcome"]["kind"] == "unsaved" and not saved


def test_several_items_for_the_cart_are_asked_one_at_a_time() -> None:
    result = _say("add the first and second to my cart", {})
    assert result["outcome"]["reason"] == "one_at_a_time"
    assert "one item at a time" in result["reply"]


def test_the_model_can_read_wording_the_rules_miss() -> None:
    saved: dict[str, dict] = {}
    provider = FakeProvider({"action": "save", "indices": [], "select_all": True})
    result = _say("stash everything you suggested for later", saved, provider=provider)
    assert provider.calls == 1 and result["outcome"]["kind"] == "saved" and len(saved) == 3


@pytest.mark.parametrize(
    "answer",
    [
        LLMError("down"),
        {"action": "teleport", "indices": [], "select_all": False},
        {"action": "save", "indices": [99], "select_all": False},
        {"action": "unclear", "indices": [], "select_all": False},
        "not json at all",
    ],
)
def test_a_bad_model_answer_falls_back_to_the_rules(answer) -> None:
    saved: dict[str, dict] = {}
    result = _say("save the second one", saved, provider=FakeProvider(answer))
    assert result["outcome"]["kind"] == "saved" and set(saved) == {"A2"}


def test_the_model_cannot_skip_the_approval_gate() -> None:
    """Even when the model reads 'add', the cart is only prepared; nothing is committed."""
    committed: list[tuple] = []
    deps = _deps({}, FakeProvider({"action": "add", "indices": [1], "select_all": False}))
    cart = dataclasses.replace(
        deps.cart,
        prepare=lambda user, **k: (
            {
                "action_id": "act-1",
                "preview": {"action": "add", "title": "Trail runner"},
                "expires_at": "2026-12-01T00:00:00",
            },
            "secret-token",
        ),
        commit=lambda *a: committed.append(a) or {},
    )
    deps = dataclasses.replace(deps, cart=cart)
    update = cart_agent.prepare(
        {"run_id": "r", "message": "put the first in my basket", "user_id": "u1",
         "previous_candidates": SHOWN, "history": []},
        deps,
    )  # fmt: skip
    assert update["cart_outcome"]["kind"] == "awaiting_approval" and not committed
    assert "secret-token" not in str(update["cart_outcome"]) + str(update["trace"])


def test_a_bare_answer_to_a_cart_question_is_routed_to_the_cart() -> None:
    from agentic.agents import router_agent

    history = [
        {"role": "user", "content": "add the first two to my cart"},
        {
            "role": "assistant",
            "route": "cart",
            "content": "Cart changes need your approval one item at a time. Which one first?",
        },
    ]
    state = {"run_id": "r", "message": "first", "history": history}
    assert router_agent.run(state, AgentDeps(search_catalog=lambda *a: ([], 0)))["route"] == "cart"
