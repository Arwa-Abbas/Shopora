"""Cart agent: propose a change, then wait for a human to approve it.

Two nodes, split on purpose because LangGraph re-runs an interrupted node from its first
line when it resumes:

* ``prepare`` has the side effect (it records a pending ``cart_actions`` row) and runs once.
* ``approve`` calls :func:`langgraph.types.interrupt` first and does nothing before it, so
  re-running it is harmless. Only after an explicit ``approve`` does it commit, using the
  single-use token that ``prepare`` obtained. Anything other than exactly ``approve`` is
  treated as a rejection, so the gate fails closed.

Which product is touched is always resolved by :mod:`agentic.agents.cart_rules` from what
the user was actually shown, and a missing or ambiguous reference becomes a question, never a
guess. When a model is available it is used only to *read the wording* ("add all of them to my
saved", "the first two") into the same structured request the rules produce; its answer is
validated, the rules are the fallback, and nothing it says can skip the approval gate.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langgraph.types import interrupt
from pydantic import BaseModel, Field, ValidationError

from agentic.agents import cart_rules
from agentic.models.base import LLMError
from agentic.observability.trace import NodeTrace
from agentic.prompts.loader import load_prompt
from agentic.tools.cart_tools import CartToolError
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState
from backend.app.services.catalog import find_title_match

PREPARE_NODE = "cart_prepare"
APPROVE_NODE = "cart_approval"
AGENT = "CartAgent"

NO_PRICE = "price unknown"

_ACTIONS = ("view", "add", "remove", "clear", "checkout", "save", "unsave", "view_saved", "unclear")


class _Interpretation(BaseModel):
    action: str
    indices: list[int] = Field(default_factory=list)
    select_all: bool = False
    quantity: int | None = None


_INTERPRET_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(_ACTIONS)},
        "indices": {"type": "array", "items": {"type": "integer"}},
        "select_all": {"type": "boolean"},
        "quantity": {"type": "integer", "nullable": True},
    },
    "required": ["action", "indices", "select_all"],
}


def _short(title: Any, limit: int = 90) -> str:
    text = " ".join(str(title or "this product").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _numbered(titles: list[Any]) -> str:
    return "\n".join(f"{i}. {_short(t)}" for i, t in enumerate(titles, start=1))


def interpret_with_model(
    state: ShoppingState,
    deps: AgentDeps,
    candidates: list[dict[str, Any]],
    cart_titles: list[str],
    trace: NodeTrace,
) -> cart_rules.CartRequest | None:
    """Read the wording of a cart or saved-items message with the model, or return ``None``.

    Any failure, or an answer that does not hold together, returns ``None`` so the rule parser
    decides instead; it is never an error for the shopper.
    """
    if deps.provider is None:
        return None
    spec = load_prompt("cart_interpreter")
    payload = {
        "conversation": (state.get("history") or [])[-8:],
        "shown": [c.get("title") or c.get("parent_asin") for c in candidates],
        "cart_lines": cart_titles,
        "current_message": state.get("message", ""),
    }
    trace.add("llm_called", data={"model": deps.provider.model, "prompt": spec.name})
    try:
        set_trace_context = getattr(deps.provider, "set_trace_context", None)
        if set_trace_context is not None:
            set_trace_context(
                run_id=state.get("run_id"),
                route=state.get("route"),
                agent="cart_interpreter",
            )
        raw = deps.provider.generate_json(
            system=spec.system_text(),
            user=json.dumps(payload, ensure_ascii=False),
            schema=_INTERPRET_SCHEMA,
            temperature=spec.temperature,
            max_output_tokens=spec.max_output_tokens,
        )
        parsed = _Interpretation.model_validate(raw)
        if parsed.action not in _ACTIONS:
            raise ValueError(f"unknown action {parsed.action!r}")
        if parsed.action == "unclear":
            trace.add("llm_succeeded", data={"action": "unclear"})
            return None
        limit = max(len(candidates), len(cart_titles), 1)
        if any(i == 0 or abs(i) > limit for i in parsed.indices):
            raise ValueError("position outside the list")
        quantity = parsed.quantity if parsed.quantity and 0 < parsed.quantity <= 10 else None
    except (LLMError, ValidationError, ValueError, TypeError, KeyError) as exc:
        trace.add(
            "llm_failed",
            status="degraded",
            message=f"{type(exc).__name__}: {exc}",
            data={"fallback": "cart rules"},
        )
        return None
    trace.add("llm_succeeded", data={"action": parsed.action, "indices": parsed.indices})
    indices = tuple(dict.fromkeys(parsed.indices))
    return cart_rules.CartRequest(
        action=parsed.action,
        quantity=quantity,
        index=indices[0] if indices else None,
        indices=indices,
        select_all=parsed.select_all,
    )


def _price(value: Any) -> str:
    return f"${value:,.2f} (historical)" if isinstance(value, int | float) else NO_PRICE


def _describe(preview: dict[str, Any]) -> str:
    title = preview.get("title") or "this product"
    action = preview.get("action")
    after = preview.get("quantity_after", 0)
    if action == "clear":
        return "remove everything from your cart"
    if action == "remove":
        return f"remove {title} from your cart"
    if action == "set_quantity":
        return f"set {title} to {after} in your cart"
    added = max(after - preview.get("quantity_before", 0), 1)
    price = _price(preview.get("historical_price"))
    return f"add {added} × **{_short(title)}** ({price}) to your cart"


def _describe_done(preview: dict[str, Any]) -> str:
    title = preview.get("title") or "the product"
    action = preview.get("action")
    after = preview.get("quantity_after", 0)
    if action == "clear":
        return "emptied your cart"
    if action == "remove":
        return f"removed {title} from your cart"
    if action == "set_quantity":
        return f"set {title} to {after} in your cart"
    added = max(after - preview.get("quantity_before", 0), 1)
    return f"added {added} × {title} to your cart"


def _cart_total(cart: dict[str, Any]) -> str:
    text = f"historical total ${cart.get('total_historical_price', 0):,.2f}"
    if cart.get("unpriced_items"):
        text += f", not counting {cart['unpriced_items']} item(s) with no price"
    return text


def _bullets(titles: list[Any]) -> str:
    return "\n".join(f"- **{_short(title)}**" for title in titles)


def cart_reply(outcome: dict[str, Any] | None) -> str:
    """The user-facing text for a cart outcome. Deterministic; never claims more than happened.

    Written as light markdown (bold, lists, paragraphs) which the chat renders.
    """
    outcome = outcome or {}
    kind = outcome.get("kind")
    if kind == "sign_in_required":
        return (
            "Sign in to use your cart and saved items.\n\n"
            "I can search and recommend as a guest, but I only change a cart or saved list "
            "that belongs to a signed-in account."
        )
    if kind == "unavailable":
        return "Cart changes are not available in this session."
    if kind == "checkout_unsupported":
        return (
            "Shopora has no checkout or payments, and prices here are historical dataset "
            "observations rather than live offers.\n\n"
            "I can add a product to your cart as a shortlist if you tell me which one."
        )
    if kind == "viewed":
        cart = outcome.get("cart") or {}
        items = cart.get("items") or []
        if not items:
            return (
                "Your cart is empty.\n\nTell me which product to add, or say "
                "*save the first one* to keep it for later."
            )
        lines = [
            f"{index}. **{_short(item['title'])}**  \n"
            f"   {item['quantity']} × {_price(item.get('historical_price'))}"
            for index, item in enumerate(items, start=1)
        ]
        return (
            f"**Your cart** ({cart.get('item_count', len(items))} item(s))\n\n"
            + "\n".join(lines)
            + f"\n\n{_cart_total(cart).capitalize()}. There is no checkout."
        )
    if kind == "saved_list":
        items = outcome.get("items") or []
        if not items:
            return (
                "You have no saved items yet.\n\n"
                "Say *save the first one* after a search to keep a product."
            )
        lines = [
            f"{index}. **{_short(item['title'])}** — {_price(item.get('historical_price'))}"
            for index, item in enumerate(items, start=1)
        ]
        return f"**Your saved items** ({len(items)})\n\n" + "\n".join(lines)
    if kind == "saved":
        new = outcome.get("new") or []
        already = outcome.get("already") or []
        parts = []
        if new:
            parts.append(f"Saved {len(new)} item(s):\n\n{_bullets(new)}")
        if already:
            parts.append(f"Already in your saved items:\n\n{_bullets(already)}")
        parts.append(
            "Open **Saved** in the sidebar to see them, or say *add the first one to my cart*."
        )
        return "\n\n".join(parts)
    if kind == "unsaved":
        removed = outcome.get("removed") or []
        if not removed:
            return "None of those were in your saved items."
        return f"Removed from your saved items:\n\n{_bullets(removed)}"
    if kind == "needs_target":
        options = outcome.get("options") or []
        reasons = {
            "nothing_shown": (
                "I don't have a product list to refer to yet. Search first, then tell me which one."
            ),
            "ambiguous": (
                "Which one do you mean? Say a number from the list, e.g. *the second one*, "
                "or *all of them* to save everything."
            ),
            "index_out_of_range": "That number is not in the list I showed you.",
            "not_in_cart": "That product is not in your cart.",
            "empty_cart": "Your cart is empty, so there is nothing to remove.",
            "one_at_a_time": (
                "Cart changes need your approval one item at a time. Which one should I add "
                "first? (You can save several at once with *save all*.)"
            ),
            "not_saved": "That product is not in your saved items.",
            "empty_saved": "You have no saved items yet.",
            "not_found": (
                f"I could not find {outcome.get('name', 'that named product')} in the catalog."
            ),
        }
        text = reasons.get(outcome.get("reason", ""), "Which product do you mean?")
        if outcome.get("reason") == "not_found":
            return text
        return f"{text}\n\n{_numbered(options)}".strip()
    if kind == "awaiting_approval":
        preview = outcome.get("preview") or {}
        return (
            f"I can {_describe(preview)}.\n\n"
            "Nothing changes until you approve it. Use the card below."
        )
    if kind == "applied":
        cart = outcome.get("cart") or {}
        text = f"Done — I {_describe_done(outcome.get('preview') or {})}."
        if outcome.get("applied") is False:
            text = "That change was already applied; nothing more was done."
        return (
            f"{text}\n\nYour cart now has {cart.get('item_count', 0)} item(s), {_cart_total(cart)}."
        )
    if kind == "rejected":
        return "Okay, I left your cart unchanged."
    if kind == "failed":
        return outcome.get("message") or "I could not change your cart."
    return (
        "I could not work out what to do with your cart. "
        "Try *show my cart* or *save the first one*."
    )


def _named_product_text(message: str) -> str | None:
    """Extract a literal product name from an add-name command."""
    text = re.sub(r"^\s*(?:please\s+)?(?:add|put)\b", "", message.strip(), flags=re.I)
    text = re.sub(r"\b(?:to|in)\s+(?:my\s+)?cart\b", "", text, flags=re.I)
    text = re.sub(r"\b(?:the|a|an)\b", "", text, flags=re.I)
    text = " ".join(text.split()).strip(" .,!?'\"")
    return text if len(text) >= 3 else None


def _saved_turn(
    request: cart_rules.CartRequest,
    candidates: list[dict[str, Any]],
    deps: AgentDeps,
    user_id: str,
    done: Any,
) -> dict[str, Any]:
    """Saved items: the shopper's own bookmarks, so they change at once and need no approval."""
    tools = deps.cart
    assert tools is not None
    if tools.save is None or tools.unsave is None or tools.saved is None:
        return done({"kind": "unavailable"}, "saved-item tools are not bound")
    saved = tools.saved(user_id)
    if request.action == "view_saved":
        return done({"kind": "saved_list", "items": saved}, "showed saved items")

    if request.action == "save":
        picks, how = cart_rules.resolve_many(request, candidates)
        if not picks:
            options = [c.get("title") or c.get("parent_asin") for c in candidates]
            return done(
                {"kind": "needs_target", "reason": how, "options": options}, f"no product ({how})"
            )
        have = {item["parent_asin"] for item in saved}
        new, already = [], []
        for pick in picks:
            tools.save(user_id, pick["parent_asin"])
            (already if pick["parent_asin"] in have else new).append(
                pick.get("title") or pick["parent_asin"]
            )
        return done({"kind": "saved", "new": new, "already": already}, f"saved {len(new)} item(s)")

    # unsave
    if not saved:
        return done(
            {"kind": "needs_target", "reason": "empty_saved", "options": []}, "nothing saved"
        )
    saved_asins = {item["parent_asin"] for item in saved}
    if request.select_all and not request.indices and not request.asin:
        targets = list(saved)
    elif request.asin:
        targets = [item for item in saved if item["parent_asin"] == request.asin]
    else:
        picks, _ = cart_rules.resolve_many(request, candidates)
        targets = [
            item for item in saved if item["parent_asin"] in {p["parent_asin"] for p in picks}
        ]
        if not picks or not targets:
            wanted = request.indices or ((request.index,) if request.index is not None else ())
            targets = [
                chosen
                for position in wanted
                if (chosen := cart_rules._by_index(saved, position)) is not None
            ]
    if not targets:
        options = [item["title"] for item in saved]
        reason = "not_saved" if saved_asins else "empty_saved"
        return done(
            {"kind": "needs_target", "reason": reason, "options": options}, "nothing matched"
        )
    for item in targets:
        tools.unsave(user_id, item["parent_asin"])
    return done(
        {"kind": "unsaved", "removed": [item["title"] for item in targets]},
        f"removed {len(targets)} saved item(s)",
    )


def prepare(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Interpret the request; for a change, record it as pending without applying it."""
    trace = NodeTrace(run_id=state.get("run_id", ""), node=PREPARE_NODE, agent=AGENT)
    user_id = state.get("user_id")

    def done(outcome: dict[str, Any], message: str, **extra: Any) -> dict[str, Any]:
        return {
            "cart_outcome": outcome,
            "trace": trace.finish(message=message),
            "degraded": [],
            **extra,
        }

    if not user_id:
        return done({"kind": "sign_in_required"}, "anonymous session; cart unavailable")
    if deps.cart is None:
        return done({"kind": "unavailable"}, "cart tools are not bound")

    message = state.get("message", "")
    candidates = list(state.get("previous_candidates") or [])

    try:
        request = cart_rules.answer_to_clarification(state.get("history") or [], message)
        source = "rules_followup"
        if request is None:
            cart_titles = (
                [i["title"] for i in deps.cart.view(user_id).get("items") or []]
                if deps.provider is not None
                else []
            )
            request = interpret_with_model(state, deps, candidates, cart_titles, trace)
            source = "model"
        if request is None:
            request = cart_rules.parse_cart_message(message)
            source = "rules"
        trace.add(
            "tool_called",
            data={"tool": "cart_request_parsed", "action": request.action, "source": source},
        )

        if request.action in {"save", "unsave", "view_saved"}:
            return _saved_turn(request, candidates, deps, user_id, done)
        if request.action == "checkout":
            return done({"kind": "checkout_unsupported"}, "checkout is out of scope")
        if request.action == "view":
            trace.add("tool_called", data={"tool": "view_cart"})
            return done({"kind": "viewed", "cart": deps.cart.view(user_id)}, "showed the cart")

        asin: str | None = None
        quantity = request.quantity
        if request.action in {"add", "remove"} and (
            len(request.indices) > 1 or (request.select_all and not request.asin)
        ):
            options = (
                [c.get("title") or c.get("parent_asin") for c in candidates]
                if request.action == "add"
                else [i["title"] for i in deps.cart.view(user_id).get("items") or []]
            )
            outcome = {"kind": "needs_target", "reason": "one_at_a_time", "options": options}
            return done(outcome, "several items named; cart changes are approved one at a time")
        if request.action == "add":
            named = (
                _named_product_text(message)
                if not request.asin and request.index is None
                else None
            )
            if named:
                match = find_title_match(named, candidates)
                if match is None:
                    rows, _ = deps.search_catalog(named, {}, 10)
                    match = find_title_match(named, rows)
                if match is None:
                    outcome = {
                        "kind": "needs_target",
                        "reason": "not_found",
                        "name": named,
                        "options": [],
                    }
                    return done(outcome, f"product not found: {named}")
                asin = match["parent_asin"]
            else:
                product, how = cart_rules.resolve_product(request, candidates)
                if product is None:
                    outcome = {
                        "kind": "needs_target",
                        "reason": how,
                        "options": [c.get("title") or c.get("parent_asin") for c in candidates],
                    }
                    return done(outcome, f"could not resolve a product ({how})")
                asin = product["parent_asin"]
        elif request.action == "remove":
            cart = deps.cart.view(user_id)
            line, how = cart_rules.resolve_cart_line(
                request, state.get("message", ""), cart.get("items") or []
            )
            if line is None:
                outcome = {
                    "kind": "needs_target",
                    "reason": how,
                    "options": [item["title"] for item in cart.get("items") or []],
                }
                return done(outcome, f"could not resolve a cart line ({how})")
            asin = line["parent_asin"]
            quantity = None

        trace.add(
            "tool_called",
            data={"tool": "prepare_cart_action", "action": request.action, "parent_asin": asin},
        )
        action, token = deps.cart.prepare(
            user_id,
            action=request.action,
            parent_asin=asin,
            quantity=quantity,
            session_id=state.get("session_id"),
        )
    except CartToolError as exc:
        trace.add("tool_failed", status="error", message=exc.message, data={"code": exc.code})
        return done({"kind": "failed", "code": exc.code, "message": exc.message}, "refused")

    trace.add(
        "approval_requested",
        status="pending",
        data={"action_id": action["action_id"], "expires_at": action["expires_at"]},
    )
    return {
        "cart_outcome": {"kind": "awaiting_approval", "preview": action["preview"]},
        "pending_approval": action,
        # Held only in graph state (never sent to the client or written to a trace).
        "approval_token": token,
        "trace": trace.finish(status="pending", message="waiting for human approval"),
        "degraded": [],
    }


def approve(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Pause for a human decision, then commit or cancel. Nothing precedes ``interrupt``."""
    pending = state.get("pending_approval") or {}
    decision = interrupt({"type": "cart_approval", **pending})

    trace = NodeTrace(run_id=state.get("run_id", ""), node=APPROVE_NODE, agent=AGENT)
    user_id = state.get("user_id") or ""
    action_id = pending.get("action_id", "")
    approved = isinstance(decision, dict) and decision.get("decision") == "approve"
    trace.add(
        "approval_resolved",
        data={"action_id": action_id, "decision": "approved" if approved else "rejected"},
    )
    cleared = {"pending_approval": None, "approval_token": None}

    assert deps.cart is not None  # prepare only creates a pending action when it is bound
    try:
        if approved:
            result = deps.cart.commit(user_id, action_id, state.get("approval_token") or "")
            outcome = {"kind": "applied", **result}
            message = "approved; cart updated"
        else:
            deps.cart.cancel(user_id, action_id)
            outcome = {"kind": "rejected"}
            message = "declined; cart unchanged"
    except CartToolError as exc:
        trace.add("tool_failed", status="error", message=exc.message, data={"code": exc.code})
        outcome = {"kind": "failed", "code": exc.code, "message": exc.message}
        message = "commit refused"
    return {
        "cart_outcome": outcome,
        "trace": trace.finish(message=message),
        "degraded": [],
        **cleared,
    }
