"""The Cart agent and the human-approval interrupt, driven through the real graph.

A fake in-memory cart stands in for the database but enforces the same rules: a change
needs the single-use token that preparing it returned. What is under test is the graph's
behaviour: pause before applying, apply only on an explicit approval, fail closed, and never
leak the token.
"""

import json
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agentic.agents import cart_agent, cart_rules, search_critic_agent
from agentic.tools.cart_tools import CartToolError, CartTools
from agentic.tools.registry import AgentDeps
from agentic.workflows.shopping import (
    ApprovalUnavailableError,
    build_shopping_graph,
    resume_turn,
    run_turn,
    thread_id_for,
)

SHOES = [
    {"parent_asin": "B000000001", "title": "Trail runner", "historical_price": 59.99},
    {"parent_asin": "B000000002", "title": "Road racer", "historical_price": 79.5},
]
TITLES = {c["parent_asin"]: c for c in SHOES}


class FakeCart:
    def __init__(self) -> None:
        self.quantities: dict[str, int] = {}
        self.actions: dict[str, dict[str, Any]] = {}
        self.commit_calls = 0

    def _view(self) -> dict[str, Any]:
        items = [
            {
                "parent_asin": asin,
                "title": TITLES[asin]["title"],
                "quantity": qty,
                "historical_price": TITLES[asin]["historical_price"],
                "price_unknown": False,
            }
            for asin, qty in self.quantities.items()
        ]
        total = sum(i["quantity"] * i["historical_price"] for i in items)
        return {
            "items": items,
            "item_count": sum(self.quantities.values()),
            "total_historical_price": round(total, 2),
            "unpriced_items": 0,
        }

    def tools(self) -> CartTools:
        def prepare(user_id, *, action, parent_asin=None, quantity=None, session_id=None):
            if parent_asin and parent_asin not in TITLES:
                raise CartToolError("product_not_found", "That product is not in the catalog.")
            action_id = f"act-{len(self.actions) + 1}"
            token = f"token-{action_id}"
            before = self.quantities.get(parent_asin, 0)
            self.actions[action_id] = {
                "user": user_id, "action": action, "asin": parent_asin,
                "quantity": quantity or 1, "token": token, "status": "pending",
            }  # fmt: skip
            preview = {
                "action": action,
                "parent_asin": parent_asin,
                "title": TITLES[parent_asin]["title"] if parent_asin else None,
                "quantity_before": before,
                "quantity_after": before + (quantity or 1) if action == "add" else 0,
                "historical_price": TITLES[parent_asin]["historical_price"]
                if parent_asin
                else None,
            }
            return {
                "action_id": action_id,
                "preview": preview,
                "expires_at": "2026-12-01T00:00:00",
            }, token

        def commit(user_id, action_id, token):
            record = self.actions.get(action_id)
            if record is None or record["user"] != user_id:
                raise CartToolError("not_found", "Cart action not found.")
            if token != record["token"]:
                raise CartToolError("bad_token", "The approval token is not valid.")
            if record["status"] != "pending":
                raise CartToolError(record["status"], "Not pending.")
            self.commit_calls += 1
            record["status"] = "committed"
            asin = record["asin"]
            if record["action"] == "add":
                self.quantities[asin] = self.quantities.get(asin, 0) + record["quantity"]
            elif record["action"] == "remove":
                self.quantities.pop(asin, None)
            else:
                self.quantities.clear()
            return {"applied": True, "cart": self._view(), "preview": {"action": record["action"],
                    "title": TITLES[asin]["title"] if asin else None, "quantity_before": 0,
                    "quantity_after": record["quantity"]}}  # fmt: skip

        def cancel(user_id, action_id):
            record = self.actions[action_id]
            if record["status"] == "pending":
                record["status"] = "cancelled"

        return CartTools(
            view=lambda _u: self._view(), prepare=prepare, commit=commit, cancel=cancel
        )


@pytest.fixture
def cart() -> FakeCart:
    return FakeCart()


@pytest.fixture
def saver() -> MemorySaver:
    return MemorySaver()


def _deps(cart: FakeCart | None, searches: list | None = None) -> AgentDeps:
    def search(query, constraints, limit):
        if searches is not None:
            searches.append((query, dict(constraints)))
        return [], 0

    return AgentDeps(search_catalog=search, provider=None, cart=cart.tools() if cart else None)


def _turn(cart, saver, message, *, user="u1", shown=None, **kwargs):
    return run_turn(
        _deps(cart),
        message=message,
        session_id="s1",
        user_id=user,
        checkpointer=saver,
        previous_candidates=SHOES if shown is None else shown,
        **kwargs,
    )


# ---------------------------------------------------------------- pure request parsing


@pytest.mark.parametrize(
    ("message", "action", "quantity", "index", "asin"),
    [
        ("show my cart", "view", None, None, None),
        ("what's in my cart", "view", None, None, None),
        ("add the second one to my cart", "add", None, 2, None),
        ("add option 1 to my cart", "add", None, 1, None),
        ("add 3 of the first to my cart", "add", 3, 1, None),
        ("add two of #2 to my cart", "add", 2, 2, None),
        ("add the last one to my cart", "add", None, -1, None),
        ("add B000000002 to my cart", "add", None, None, "B000000002"),
        ("remove the first from my cart", "remove", None, 1, None),
        ("clear my cart", "clear", None, None, None),
        ("empty cart", "clear", None, None, None),
        ("checkout", "checkout", None, None, None),
        ("buy this", "checkout", None, None, None),
    ],
)
def test_requests_are_parsed(message, action, quantity, index, asin) -> None:
    request = cart_rules.parse_cart_message(message)
    assert (request.action, request.quantity, request.index, request.asin) == (
        action, quantity, index, asin,
    )  # fmt: skip


def test_a_product_reference_is_resolved_only_against_what_was_shown() -> None:
    ask = cart_rules.CartRequest(action="add", index=2)
    assert cart_rules.resolve_product(ask, SHOES)[0]["parent_asin"] == "B000000002"
    assert cart_rules.resolve_product(cart_rules.CartRequest("add", index=9), SHOES)[1] == (
        "index_out_of_range"
    )
    assert cart_rules.resolve_product(cart_rules.CartRequest("add"), SHOES)[1] == "ambiguous"
    assert cart_rules.resolve_product(cart_rules.CartRequest("add"), [])[1] == "nothing_shown"
    only = cart_rules.resolve_product(cart_rules.CartRequest("add"), SHOES[:1])
    assert only[0]["parent_asin"] == "B000000001" and only[1] == "only_option"


# ------------------------------------------------------------------ routing and sign-in


def test_anonymous_sessions_never_reach_the_cart(cart, saver) -> None:
    state = run_turn(_deps(None), message="add the first to my cart", session_id="s", user_id=None)
    assert state["route"] == "cart" and not state.get("pending_approval")
    assert "sign in" in state["reply"].lower()


def test_viewing_the_cart_needs_no_approval(cart, saver) -> None:
    cart.quantities = {"B000000001": 2}
    state = _turn(cart, saver, "show my cart")
    assert not state.get("pending_approval")
    reply = state["reply"]
    assert "Trail runner" in reply and "2 × $59.99" in reply and "no checkout" in reply.lower()


def test_checkout_is_declined_honestly(cart, saver) -> None:
    state = _turn(cart, saver, "checkout my cart")
    assert not state.get("pending_approval")
    assert "no checkout" in state["reply"].lower()
    assert cart.actions == {}


# -------------------------------------------------------------------- the approval gate


def test_adding_pauses_and_changes_nothing_until_approved(cart, saver) -> None:
    state = _turn(cart, saver, "add the second one to my cart")
    assert state["pending_approval"]["preview"]["title"] == "Road racer"
    assert cart.quantities == {} and cart.commit_calls == 0  # nothing applied at the pause
    assert "reply" not in state  # the turn has not finished
    assert "run_completed" not in {e["event_type"] for e in state["trace"]}
    assert "approve" in cart_agent.cart_reply(state["cart_outcome"]).lower()


def test_approval_applies_the_change_exactly_once(cart, saver) -> None:
    paused = _turn(cart, saver, "add the second one to my cart")
    done = resume_turn(
        _deps(cart),
        session_id="s1",
        run_id=paused["run_id"],
        decision="approve",
        checkpointer=saver,
    )
    assert cart.quantities == {"B000000002": 1} and cart.commit_calls == 1
    assert done["cart_outcome"]["kind"] == "applied"
    assert "added 1 × Road racer to your cart" in done["reply"]
    assert "1 item(s)" in done["reply"]
    assert not done.get("pending_approval") and not done.get("approval_token")
    events = [e["event_type"] for e in done["trace"]]
    assert events.index("approval_requested") < events.index("approval_resolved")
    assert events[-1] == "run_completed"


def test_rejection_leaves_the_cart_unchanged_and_cancels_the_action(cart, saver) -> None:
    paused = _turn(cart, saver, "add the first to my cart")
    done = resume_turn(
        _deps(cart), session_id="s1", run_id=paused["run_id"], decision="reject", checkpointer=saver
    )
    assert cart.quantities == {} and cart.commit_calls == 0
    assert list(cart.actions.values())[0]["status"] == "cancelled"
    assert "unchanged" in done["reply"].lower()


@pytest.mark.parametrize(
    "answer", ["yes", "ok", "", 0, {"decision": "Approve"}, {"approved": True}]
)
def test_anything_but_an_explicit_approve_fails_closed(cart, saver, answer) -> None:
    paused = _turn(cart, saver, "add the first to my cart")
    graph = build_shopping_graph(_deps(cart), checkpointer=saver)
    config = {"configurable": {"thread_id": thread_id_for("s1", paused["run_id"])}}
    done = graph.invoke(Command(resume=answer), config=config)
    assert cart.quantities == {} and cart.commit_calls == 0
    assert done["cart_outcome"]["kind"] == "rejected"


def test_the_approval_token_never_reaches_a_trace_or_the_finished_state(cart, saver) -> None:
    paused = _turn(cart, saver, "add the first to my cart")
    token = next(iter(cart.actions.values()))["token"]
    assert token not in json.dumps(paused["trace"])
    done = resume_turn(
        _deps(cart),
        session_id="s1",
        run_id=paused["run_id"],
        decision="approve",
        checkpointer=saver,
    )
    assert token not in json.dumps(done, default=str)


def test_a_decision_with_nothing_waiting_is_refused(cart, saver) -> None:
    with pytest.raises(ApprovalUnavailableError):
        resume_turn(
            _deps(cart), session_id="s1", run_id="nope", decision="approve", checkpointer=saver
        )

    paused = _turn(cart, saver, "add the first to my cart")
    args = {"session_id": "s1", "run_id": paused["run_id"], "checkpointer": saver}
    resume_turn(_deps(cart), decision="approve", **args)
    with pytest.raises(ApprovalUnavailableError):  # a second click cannot apply it again
        resume_turn(_deps(cart), decision="approve", **args)
    assert cart.commit_calls == 1


def test_an_invalid_decision_is_rejected_before_touching_the_graph(cart, saver) -> None:
    with pytest.raises(ValueError):
        resume_turn(_deps(cart), session_id="s1", run_id="x", decision="maybe", checkpointer=saver)


def test_runs_do_not_share_state_and_finished_runs_are_released(cart, saver) -> None:
    paused = _turn(cart, saver, "add the first to my cart")
    other = _turn(cart, saver, "hello there")  # a later turn in the same session
    assert other["route"] == "smalltalk" and not other.get("pending_approval")
    assert not other.get("cart_outcome")  # nothing leaked from the paused run
    resume_turn(
        _deps(cart),
        session_id="s1",
        run_id=paused["run_id"],
        decision="approve",
        checkpointer=saver,
    )
    assert not any(key[0].startswith("s1:") for key in saver.storage)  # all threads released


# ---------------------------------------------------------- ambiguity becomes a question


def test_an_ambiguous_reference_asks_instead_of_guessing(cart, saver) -> None:
    state = _turn(cart, saver, "add it to my cart")
    assert not state.get("pending_approval") and cart.actions == {}
    assert "Trail runner" in state["reply"] and "Road racer" in state["reply"]


def test_nothing_shown_yet_asks_for_a_search_first(cart, saver) -> None:
    state = _turn(cart, saver, "add the first to my cart", shown=[])
    assert "search first" in state["reply"].lower() and cart.actions == {}


def test_an_out_of_range_number_is_refused(cart, saver) -> None:
    state = _turn(cart, saver, "add option 7 to my cart")
    assert "not in the list" in state["reply"] and cart.actions == {}


def test_an_unknown_product_id_is_refused_by_the_catalog_not_trusted(cart, saver) -> None:
    state = _turn(cart, saver, "add B0ZZZZZZ99 to my cart")
    assert not state.get("pending_approval")
    assert "not in the catalog" in state["reply"]


def test_an_unknown_named_product_is_not_added(cart, saver) -> None:
    state = _turn(cart, saver, "add the Zorbonix jacket to my cart")
    assert not state.get("pending_approval")
    assert "Zorbonix jacket" in state["reply"]
    assert "could not find" in state["reply"].lower()
    assert cart.actions == {}


def test_partial_named_product_matches_title_before_adding(cart, saver) -> None:
    paused = _turn(cart, saver, "add Trail runner to my cart")
    assert paused["pending_approval"]["preview"]["parent_asin"] == "B000000001"


def test_removal_resolves_against_the_cart_not_the_search_list(cart, saver) -> None:
    cart.quantities = {"B000000001": 1, "B000000002": 3}
    paused = _turn(cart, saver, "remove the second from my cart", shown=[])
    assert paused["pending_approval"]["preview"]["parent_asin"] == "B000000002"
    resume_turn(
        _deps(cart),
        session_id="s1",
        run_id=paused["run_id"],
        decision="approve",
        checkpointer=saver,
    )
    assert cart.quantities == {"B000000001": 1}


# ------------------------------------------------------------------------------- memory


def test_stored_budget_fills_a_missing_limit_but_never_overrides_one(cart, saver) -> None:
    searches: list = []
    prefs = {"max_price": 50, "min_rating": 4.0}

    def first_search(message: str, **extra) -> dict:
        """Constraints of the first catalog call of a turn (retries are covered elsewhere)."""
        start = len(searches)
        run_turn(_deps(cart, searches), message=message, session_id="s", **extra)
        return searches[start][1]

    assert first_search("running shoes", preferences=prefs) == {
        "max_price": 50.0,
        "min_rating": 4.0,
    }
    explicit = first_search("running shoes under $30", preferences=prefs)
    assert explicit["max_price"] == 30.0  # the explicit request wins
    assert explicit["min_rating"] == 4.0
    assert first_search("running shoes") == {}  # no memory, no invented limits


def test_a_bare_selection_answers_the_which_one_question() -> None:
    asked = [
        {"role": "user", "content": "can u add this item to cart"},
        {"role": "assistant", "content": "Which one do you mean? Say a number from the list."},
    ]
    request = cart_rules.answer_to_clarification(asked, "first one")
    assert request is not None and (request.action, request.index) == ("add", 1)
    # Without a pending question, or with an unrelated reply, nothing is inferred.
    assert cart_rules.answer_to_clarification([], "first one") is None
    assert cart_rules.answer_to_clarification(asked, "show my cart") is None
    chatty = [*asked[:1], {"role": "assistant", "content": "Here are some shoes."}]
    assert cart_rules.answer_to_clarification(chatty, "first one") is None


@pytest.fixture(autouse=True)
def _single_attempt_search(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about routing, not the retry loop (see test_search_critic.py)."""
    monkeypatch.setattr(search_critic_agent, "MIN_RESULTS", 1)
