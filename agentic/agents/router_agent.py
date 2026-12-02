"""Router / Planner agent.

Normalizes the user's message into a route plus hard constraints. When a
provider is configured it asks the LLM for a structured decision and validates
it with Pydantic; any failure (network, bad JSON, unknown route) falls back to
the deterministic rules and records a `degraded` marker instead of failing the
turn. The Router selects one minimal route; it never activates every agent.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from agentic.agents import cart_rules
from agentic.agents.intent_rules import (
    RuleDecision,
    classify_with_history,
    extract_refinement,
    is_follow_up,
    mentions_catalog_source,
    mentions_web_source,
    strip_source_terms,
)
from agentic.memory import extract as memory_rules
from agentic.models.base import LLMError
from agentic.observability.trace import NodeTrace
from agentic.prompts.loader import load_prompt
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import CATALOG_ROUTES, ROUTES, ShoppingState

NODE = "router"
AGENT = "RouterAgent"

_GENERIC_PRODUCT_WORDS = frozenset({
    "shoe", "shoes", "sneaker", "sneakers", "boot", "boots", "sandal", "sandals",
    "heel", "heels", "loafer", "loafers", "trainer", "trainers", "dress", "dresses",
    "gown", "gowns", "shirt", "shirts", "tshirt", "t-shirt", "tee", "top", "tops",
    "blouse", "sweater", "hoodie", "hoodies", "sweatshirt", "jacket", "jackets",
    "coat", "coats", "blazer", "parka", "jeans", "pant", "pants", "trouser",
    "trousers", "short", "shorts", "skirt", "skirts", "legging", "leggings",
    "bag", "bags", "backpack", "purse", "handbag", "tote", "wallet", "watch",
    "watches", "belt", "belts", "scarf", "hat", "cap", "sunglasses", "jewelry",
    "necklace", "earring", "earrings", "ring", "socks", "glove", "gloves",
    "running", "summer", "winter", "spring", "fall", "pastel", "formal", "casual",
    "red", "blue", "green", "black", "white", "pink", "purple", "yellow", "orange",
    "brown", "gray", "grey", "gold", "silver", "beige", "navy", "light", "dark",
    "long", "short", "slim", "skinny", "wide", "cotton", "leather", "denim",
})


def _looks_like_named_product(search_query: str) -> bool:
    """A specific name beside a generic category should bypass the source-choice prompt."""
    words = [word.lower().strip("-") for word in search_query.split() if word.strip("-")]
    return len(words) >= 2 and any(word not in _GENERIC_PRODUCT_WORDS for word in words)


class RouterConstraints(BaseModel):
    """Hard constraints the user explicitly stated."""

    category: str | None = None
    min_price: float | None = Field(default=None, ge=0)
    max_price: float | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class RouterDecision(BaseModel):
    """Structured output contract for the router prompt."""

    route: str
    search_query: str = ""
    constraints: RouterConstraints = Field(default_factory=RouterConstraints)
    rationale: str = ""


#: JSON Schema handed to the provider's structured-output mode.
ROUTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": list(ROUTES)},
        "search_query": {"type": "string"},
        "constraints": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "nullable": True},
                "min_price": {"type": "number", "nullable": True},
                "max_price": {"type": "number", "nullable": True},
                "min_rating": {"type": "number", "nullable": True},
            },
        },
        "rationale": {"type": "string"},
    },
    "required": ["route", "search_query", "rationale"],
}


def _sanity_check(decision: RouterDecision, fallback: RuleDecision) -> tuple[RouterDecision, bool]:
    """Reject model output that is structurally valid but unusable.

    Returns the decision and whether it had to be repaired from the
    deterministic rules. A repair is reported as degraded rather than passing
    silently, so the trace never hides that the model returned junk.
    """
    if decision.route not in ROUTES:
        raise ValueError(f"unknown route {decision.route!r}")
    repaired = False
    if decision.route in {"search", "web"} and not decision.search_query.strip():
        # A search with no query is useless; borrow the deterministic query.
        if not fallback.search_query.strip():
            raise ValueError("search route without a query")
        decision = decision.model_copy(update={"search_query": fallback.search_query})
        repaired = True
    constraints = decision.constraints
    if (
        constraints.min_price is not None
        and constraints.max_price is not None
        and constraints.min_price > constraints.max_price
    ):
        raise ValueError("min_price exceeds max_price")
    return decision, repaired


def _from_rules(rule: RuleDecision) -> RouterDecision:
    constraints = dict(rule.constraints)
    # category_hint is advisory only; it is not applied as a hard SQL filter
    # because dataset categories do not match our coarse buckets exactly.
    constraints.pop("category_hint", None)
    return RouterDecision(
        route=rule.route,
        search_query=rule.search_query,
        constraints=RouterConstraints(**constraints),
        rationale=rule.rationale or "deterministic rules",
    )


def _needs_llm_assistance(rule: RuleDecision, message: str) -> bool:
    if rule.route == "clarify":
        return True
    if rule.route == "smalltalk":
        words = {word.strip(".,!?;:") for word in message.lower().split()}
        shopping_signals = {
            "anything",
            "find",
            "looking",
            "need",
            "shop",
            "shopping",
            "something",
            "want",
        }
        return bool(words & shopping_signals)
    return False


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Router node: message -> route + constraints."""
    run_id = state.get("run_id", "")
    message = state.get("message", "")
    history = state.get("history", []) or []
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    rule_decision = classify_with_history(message, history)
    decision = _from_rules(rule_decision)
    degraded: list[str] = []
    source = "rules"

    if deps.provider is not None and _needs_llm_assistance(rule_decision, message):
        spec = load_prompt("router")
        trace.add("llm_called", data={"model": deps.provider.model, "prompt": spec.name})
        try:
            set_trace_context = getattr(deps.provider, "set_trace_context", None)
            if set_trace_context is not None:
                set_trace_context(run_id=run_id, route=decision.route, agent="router")
            payload = deps.provider.generate_json(
                system=spec.system_text(),
                user=json.dumps(
                    {"conversation": history[-12:], "current_message": message},
                    ensure_ascii=False,
                ),
                schema=ROUTER_SCHEMA,
                temperature=spec.temperature,
                max_output_tokens=spec.max_output_tokens,
            )
            decision, repaired = _sanity_check(
                RouterDecision.model_validate(payload), rule_decision
            )
            source = "llm_repaired" if repaired else "llm"
            if repaired:
                degraded.append("router_llm_repaired")
                trace.add(
                    "llm_succeeded",
                    status="degraded",
                    message="model omitted a search query; filled from deterministic rules",
                    data={"route": decision.route},
                )
            else:
                trace.add("llm_succeeded", data={"route": decision.route})
        except (LLMError, ValidationError, ValueError) as exc:
            degraded.append("router_llm_fallback")
            trace.add(
                "llm_failed",
                status="degraded",
                message=f"{type(exc).__name__}: {exc}",
                data={"fallback": "deterministic rules"},
            )

    # A plain statement of a preference ("I wear size M") is for the Memory agent, not a
    # search. Rules decide this even when the model says otherwise: storing something about a
    # person must never depend on a guess, and a request is never mistaken for a statement.
    memory_then_search = False
    if decision.route in {"clarify", "smalltalk", "search", "recommend", "remember"}:
        statements = memory_rules.extract(message)
        read_request = memory_rules.extract_read_request(message)
        if statements:
            if memory_rules.is_request(message) and decision.route in {"search", "recommend"}:
                memory_then_search = True
                source = "memory_rules_mixed"
            elif decision.route != "remember":
                decision = decision.model_copy(
                    update={"route": "remember", "rationale": "states a preference"}
                )
                source = "memory_rules"
        elif decision.route == "remember" and read_request is None:
            decision = decision.model_copy(update={"route": "clarify"})

    # A bare "first one" answering the cart agent's own question belongs to the cart, whatever
    # the classifier made of three words with no product in them.
    if decision.route != "cart" and cart_rules.answer_to_clarification(history, message):
        decision = decision.model_copy(
            update={"route": "cart", "rationale": "answer to a cart question"}
        )
        source = "cart_followup"

    constraints = decision.constraints.to_dict()
    # Dataset main_category values are broad (typically "AMAZON FASHION").
    # Model-generated product labels such as "running shoes" are search terms,
    # not exact database category values, so never apply them as a hard filter.
    constraints.pop("category", None)

    # Refinements operate on candidates already shown in this conversation.
    # With previous candidates, bypass catalog and web; without them, search normally.
    refinement = extract_refinement(message)
    previous_candidates = state.get("previous_candidates") or []
    search_override: dict[str, Any] | None = None
    if refinement:
        search_override = {
            "query": decision.search_query,
            "constraints": dict(constraints),
            "refinement": refinement,
            "fallback": not bool(previous_candidates),
        }
        previous_turn = next((m for m in reversed(history) if m.get("role") == "assistant"), None)
        previous_turn_route = (previous_turn or {}).get("route")
        target_route = "web" if previous_turn_route == "web" else "search"
        # target_route = "web" if previous_turn_route == "web" and previous_candidates else "search"
        decision = decision.model_copy(update={"route": target_route})
        # decision = decision.model_copy(update={"route": "search"})
        source = "previous_results_refinement" if previous_candidates else "refinement_fallback"

    # Where to look: a plain product search can be answered from the catalog or the live web,
    # and the shopper decides. A choice already made (in the message, or by the previous turn
    # of this conversation) is not asked again.
    choices: list[dict[str, str]] = []
    if (
        decision.route == "search"
        and deps.search_web is not None
        and refinement is None
    ):
        previous = next((m for m in reversed(history) if m.get("role") == "assistant"), None)
        previous_route = (previous or {}).get("route")
        if mentions_web_source(message):
            decision = decision.model_copy(update={"route": "web"})
        elif mentions_catalog_source(message):
            pass
        elif _looks_like_named_product(decision.search_query):
            pass
        elif is_follow_up(message) and previous_route in {"search", "web", "recommend"}:
            if previous_route == "web":
                decision = decision.model_copy(update={"route": "web"})
        else:
            base = strip_source_terms(message).strip()
            choices = [
                {"label": "Search Amazon dataset catalog", "message": f"{base} from the catalog"},
                {"label": "Search live web stores", "message": f"{base} on the web"},
            ]
            decision = decision.model_copy(
                update={"route": "ask_source", "rationale": "asking where to search"}
            )
            source = "ask_source"

    # Memory: a stored budget or rating floor fills in only what the user did not say this
    # turn, and only for routes that search. An explicit request always wins.
    preferences = state.get("preferences") or {}
    applied: dict[str, Any] = {}
    if decision.route in CATALOG_ROUTES:
        for key in ("max_price", "min_rating"):
            stored = preferences.get(key)
            if key not in constraints and isinstance(stored, int | float):
                constraints[key] = float(stored)
                applied[key] = float(stored)
    trace.add(
        "router_decision",
        data={
            "route": decision.route,
            "source": source,
            "constraints": constraints,
            "preferences_applied": applied,
            "search_query": decision.search_query,
        },
    )

    return {
        "route": decision.route,
        "choices": choices,
        "search_query": decision.search_query,
        "constraints": constraints,
        "search_override": search_override,
        "router_rationale": decision.rationale,
        "trace": trace.finish(message=f"routed to {decision.route}"),
        "degraded": degraded,
        "memory_then_search": memory_then_search,
    }
