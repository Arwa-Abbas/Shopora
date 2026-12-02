"""Response agent.

Writes the user-facing reply. When a provider is configured the LLM writes the
narrative, but only from facts already placed in state by earlier nodes — the
prompt receives a compact fact sheet, never raw database access. Without a
provider (or on failure) a deterministic template produces the same
information. Either way the agent never invents a product, price, or rating.
"""

from __future__ import annotations

import json
from typing import Any

from agentic.agents.cart_agent import cart_reply
from agentic.agents.search_critic_agent import effective_search, relaxation_note
from agentic.models.base import LLMError
from agentic.observability.trace import NodeTrace
from agentic.prompts.loader import load_prompt
from agentic.tools.registry import AgentDeps
from agentic.workflows.state import ShoppingState

NODE = "response"
AGENT = "ResponseAgent"

CLARIFY_REPLY = (
    "I can search a local Amazon Fashion catalog for you. Tell me what you are looking for "
    'and any limits that matter, for example "running shoes under $60 with good reviews".'
)
SMALLTALK_REPLY = (
    "I am Shopora, a shopping assistant for a local Amazon Fashion catalog. I can search for "
    "products, filter by budget and rating, and show the reviews behind each result. "
    "What are you shopping for?"
)
COMPARE_REPLY = (
    "I can compare products once we have some on screen. Search for what you need first, "
    "then tell me which ones to compare."
)
RECOMMEND_EMPTY_REPLY = (
    "I could not rank anything for that. Nothing in the catalog satisfied every "
    "requirement, so there is no shortlist to justify. Relaxing the budget or the "
    "rating filter would widen it."
)


def _price_text(candidate: dict[str, Any]) -> str:
    price = candidate.get("historical_price")
    return f"${price:,.2f}" if isinstance(price, int | float) else "price unknown"


def _rating_text(candidate: dict[str, Any]) -> str:
    rating = candidate.get("average_rating")
    count = candidate.get("rating_number")
    if not isinstance(rating, int | float):
        return "no rating"
    if isinstance(count, int) and count > 0:
        return f"{rating:.1f}/5 from {count:,} ratings"
    return f"{rating:.1f}/5"


def _fact_sheet(state: ShoppingState) -> str:
    """Compact, grounded facts handed to the LLM. Nothing else is in scope."""
    candidates = state.get("candidates", []) or []
    facts = {
        "user_message": state.get("message", ""),
        "search_query": effective_search(state)[0],
        "constraints": effective_search(state)[1],
        "total_matches": state.get("candidate_total", 0),
        "products": [
            {
                "title": c.get("title"),
                "store": c.get("store"),
                "historical_price": c.get("historical_price"),
                "average_rating": c.get("average_rating"),
                "rating_number": c.get("rating_number"),
                "price_unknown": c.get("price_unknown", False),
            }
            for c in candidates[:8]
        ],
    }
    return json.dumps(facts, ensure_ascii=False, indent=2)


def _clip(title: Any, limit: int = 90) -> str:
    text = " ".join(str(title).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _template_search_reply(state: ShoppingState) -> str:
    candidates = state.get("candidates", []) or []
    query = effective_search(state)[0] or "your request"
    override = state.get("search_override") or {}
    refinement = override.get("refinement")

    if override.get("fallback"):
        prefix = "There were no previous results to refine, so I searched the catalog."
        if not candidates:
            return f"{prefix} Nothing in the catalog matched \"{query}\"."
        total = state.get("candidate_total", len(candidates))
        lead = f"{prefix} Found {total:,} matches for \"{query}\"; here are the top {len(candidates)}."
        lines = "\n".join(
            f"- **{_clip(c.get('title', 'Untitled'))}** — {_price_text(c)} ({_rating_text(c)})"
            for c in candidates[:3]
        )
        return f"{lead}\n\n{lines}"

    if refinement:
        previous = state.get("previous_candidates", []) or []
        numeric_key = "historical_price" if refinement.startswith("price") else "average_rating"
        usable = [
            item for item in previous
            if isinstance(item.get(numeric_key), int | float)
        ]
        reverse = refinement in {"price_desc", "rating_desc"}
        candidates = sorted(
            usable,
            key=lambda item: float(item[numeric_key]),
            reverse=reverse,
        )
        if not candidates:
            return "Nothing in the previous results matched that refinement. You can search again for a different set of results."
        lead = "Refined the previous results: " + (
            "most expensive first."
            if refinement == "price_desc"
            else "highest rated first."
            if refinement == "rating_desc"
            else "lowest price first."
        )
        lines = "\n".join(
            f"- **{_clip(c.get('title', 'Untitled'))}** — {_price_text(c)} ({_rating_text(c)})"
            for c in candidates[:3]
        )
        return f"{lead}\n\n{lines}"

    if not candidates:
        return (
            f'I couldn\'t find anything called "{query}" in the catalog. '
            "I can search the web for it, or you can try a different name."
        )

    total = state.get("candidate_total", len(candidates))
    lead = f'Found {total:,} matches for "{query}"; here are the top {len(candidates)}.'
    lines = "\n".join(
        f"- **{_clip(c.get('title', 'Untitled'))}** — {_price_text(c)} ({_rating_text(c)})"
        for c in candidates[:3]
    )
    return f"{lead}\n\n{lines}"


def _recommendation_reply(state: ShoppingState) -> str:
    """The Recommendation agent already wrote a grounded explanation; use it.

    Re-narrating it here would mean a second model call over the same facts,
    with a second chance to drift from them.
    """
    recommendations = state.get("recommendations", {}) or {}
    explanation = str(recommendations.get("explanation") or "").strip()
    if explanation:
        return explanation
    return RECOMMEND_EMPTY_REPLY


def _ask_source_reply(state: ShoppingState) -> str:
    query = _clip(state.get("search_query") or state.get("message") or "that", 60)
    return f"Where should I search for **{query}**?"


def _web_reply(state: ShoppingState) -> str:
    query = _clip(state.get("search_query") or state.get("message") or "that", 60)
    status = state.get("web_status")
    if status == "unavailable":
        return (
            "Live web search isn't available on this server right now "
            "(it needs the `ddgs` package). I can search the catalog instead."
        )
    if status == "failed":
        return (
            "I couldn't reach web search just now. Try again in a moment, "
            "or ask me to search the catalog."
        )
    ranked = state.get("ranked_candidates") or []
    recommendations = state.get("recommendations") or {}
    excluded = recommendations.get("excluded") or []
    constraints = state.get("constraints") or {}
    if not ranked:
        if excluded:
            return (
                f"I found web results for **{query}**, but none fit your limits "
                f"({_limits(constraints)}). Try a higher budget, or search the catalog."
            )
        return (
            f"The web search for **{query}** returned nothing I could use. "
            "Try different words, or search the catalog."
        )
    stores = list(dict.fromkeys(item["store"] for item in ranked))[:4]
    rated = sum(1 for item in ranked if item.get("average_rating") is not None)
    priced = sum(1 for item in ranked if item.get("historical_price") is not None)
    lines = [
        f"I searched the web for **{query}** and ranked {len(ranked)} options "
        f"from {', '.join(stores)}.",
        f"- {priced} show a price and {rated} show a star rating in their search listing; "
        "the rest are marked so you can check the store.",
    ]
    if excluded:
        lines.append(
            f"- {len(excluded)} more were left out for not fitting {_limits(constraints)}."
        )
    lines.append(
        "\nOpen a card to see it on the store's own site. Ratings and prices are read from "
        "search snippets and no review text was read, so confirm on the page before you buy."
    )
    return "\n".join(lines)


def _limits(constraints: dict[str, Any]) -> str:
    parts = []
    if constraints.get("max_price") is not None:
        parts.append(f"under ${constraints['max_price']:,.0f}")
    if constraints.get("min_price") is not None:
        parts.append(f"over ${constraints['min_price']:,.0f}")
    if constraints.get("min_rating") is not None:
        parts.append(f"rated {constraints['min_rating']}+ stars")
    return " and ".join(parts) or "your requirements"


def _comparison_reply(state: ShoppingState) -> str:
    comparison = state.get("comparison") or {}
    status = comparison.get("status")
    if status == "ok":
        products = comparison.get("products", [])
        verdict = comparison.get("verdict") or {}
        verdict_status = verdict.get("status")
        if verdict_status == "winner":
            lines = [verdict["summary"]]
        elif verdict_status == "tie":
            tied = [
                products[i]["title"]
                for i in verdict.get("preferred_indices", [])
                if i < len(products)
            ]
            names = " and ".join(tied) if tied else "The products"
            lines = [
                f"{names} are tied on the available price, rating, and review evidence.",
                "Which matters more to you: lower price, higher rating, "
                "or stronger review evidence?",
            ]
        elif verdict_status == "needs_data":
            missing = ", ".join(verdict.get("missing", []))
            lines = [
                "I do not have enough complete price, rating, or review data"
                + (f" for {missing}" if missing else "")
                + " to choose confidently.",
                "Which factor matters most to you: lower price, higher rating, "
                "or stronger reviews?",
            ]
        else:
            lines = [f"Here is a side-by-side of {len(products)} products."]
        winners = comparison.get("winners", {})
        labels = {
            "cheapest": "Lowest price",
            "highest_rated": "Highest rating",
            "best_reviews": "Best review quality",
        }
        for key, label in labels.items():
            if key in winners:
                lines.append(f"- {label}: **{products[winners[key]]['title']}**")
        lines.extend(f"- {note}" for note in comparison.get("notes", []))
        if len(lines) == 1:
            lines.append("- No product clearly wins on price, rating or reviews.")
        return "\n".join(lines)
    if status == "index_out_of_range":
        shown = comparison.get("shown", 0)
        return f"I only showed {shown} products last time. Pick from those positions to compare."
    if status == "need_two":
        return "I need at least two products to compare. Name two, or say which of the results."
    if status == "not_found":
        names = comparison.get("names_text") or ", ".join(comparison.get("names", []))
        return f"I could not find {names or 'that named product'} in the catalog."
    if status == "unavailable":
        return "I could not look those products up just now. Try again in a moment."
    return COMPARE_REPLY


def _memory_reply(state: ShoppingState) -> str:
    outcome = state.get("memory_outcome") or {}
    status = outcome.get("status")
    if outcome.get("read"):
        if status == "sign_in":
            return "Sign in to view the preferences stored in your profile."
        preferences = outcome.get("preferences") or {}
        labels = {
            "sizes": "your size",
            "colors": "your favourite colours",
            "avoid": "things you avoid",
            "style_notes": "your style",
            "max_price": "your budget",
            "min_rating": "your rating floor",
        }
        lines: list[str] = []
        for key in outcome.get("keys") or []:
            value = preferences.get(key)
            if value is None or value == []:
                continue
            if key == "sizes":
                lines.append(f"Your size is {', '.join(value)}.")
            elif key == "colors":
                lines.append(f"Your favourite colours are {', '.join(value)}.")
            elif key == "avoid":
                lines.append(f"You avoid {', '.join(value)}.")
            elif key == "style_notes":
                lines.append(f"Your style is {value}.")
            elif key == "max_price":
                lines.append(f"Your budget is ${float(value):,.0f}.")
            elif key == "min_rating":
                lines.append(f"Your rating floor is {float(value):g}+ stars.")
        if lines:
            return "\n".join(lines)
        labels_text = " and ".join(labels[key] for key in (outcome.get("keys") or []) if key in labels)
        subject = labels_text or "your preferences"
        return f"I don't have {subject} stored yet. Tell me one to save it to your profile."
    if status == "sign_in":
        return "Sign in and I can remember that for you. Preferences are saved to your account."
    if status in {"saved", "forgot"}:
        lines = []
        saved = outcome.get("saved", [])
        if saved:
            lines.append("Got it, I saved this to your profile:")
            lines.extend(f"- {item['summary']}" for item in saved)
        forgotten = outcome.get("forgotten", [])
        if forgotten:
            lines.append("Done, I " + "; ".join(forgotten) + ".")
        keys = {item["key"] for item in saved}
        if keys & {"max_price", "min_rating"}:
            lines.append(
                "Your budget and rating defaults apply to future searches unless you say otherwise."
            )
        lines.append("You can review or change everything on the Memory page.")
        return "\n".join(lines)
    if status == "refused":
        return "I could not save that: " + "; ".join(outcome.get("refused", []))
    return "Tell me what to remember, for example: I wear size M, or my budget is usually $80."


def _deterministic_reply(state: ShoppingState) -> str:
    route = state.get("route", "clarify")
    if route == "ask_source":
        return _ask_source_reply(state)
    if route == "web":
        return _web_reply(state)
    if route == "recommend":
        return _recommendation_reply(state)
    if route == "search":
        return _template_search_reply(state)
    if route == "compare":
        return _comparison_reply(state)
    if route == "remember":
        return _memory_reply(state)
    if route == "cart":
        return cart_reply(state.get("cart_outcome"))
    if route == "smalltalk":
        return SMALLTALK_REPLY
    return CLARIFY_REPLY


def _with_relaxation_note(state: ShoppingState, reply: str) -> str:
    note = relaxation_note(state)
    return f"{note}\n\n{reply}" if note else reply


def run(state: ShoppingState, deps: AgentDeps) -> dict[str, Any]:
    """Response node: state + evidence -> natural-language reply."""
    run_id = state.get("run_id", "")
    route = state.get("route", "clarify")
    trace = NodeTrace(run_id=run_id, node=NODE, agent=AGENT)

    override = state.get("search_override") or {}
    refinement_candidates: list[dict[str, Any]] | None = None
    refinement_total: int | None = None
    if route in {"search", "web"} and override.get("refinement") and not override.get("fallback"):
        previous = state.get("previous_candidates", []) or []
        numeric_key = (
            "historical_price"
            if str(override["refinement"]).startswith("price")
            else "average_rating"
        )
        usable = [
            item for item in previous
            if isinstance(item.get(numeric_key), int | float)
        ]
        reverse = override["refinement"] in {"price_desc", "rating_desc"}
        refinement_candidates = sorted(
            usable,
            key=lambda item: float(item[numeric_key]),
            reverse=reverse,
        )
        refinement_total = len(refinement_candidates)
        state["candidates"] = refinement_candidates
        state["candidate_total"] = refinement_total

    reply = _deterministic_reply(state)
    degraded: list[str] = []

    if route == "recommend":
        # Ownership: the Recommendation agent owns this narrative because it
        # owns the score components behind it. Nothing further to generate.
        return {
            "reply": _with_relaxation_note(state, reply),
            "trace": trace.finish(message="passed through the grounded recommendation explanation"),
            "degraded": [],
        }

    # Only the search route benefits from generated prose; the other routes are
    # fixed, safe copy and must not drift between runs.
    if deps.provider is not None and route == "search" and (state.get("candidates") or []):
        spec = load_prompt("response")
        trace.add("llm_called", data={"model": deps.provider.model, "prompt": spec.name})
        try:
            set_trace_context = getattr(deps.provider, "set_trace_context", None)
            if set_trace_context is not None:
                set_trace_context(
                    run_id=state.get("run_id"),
                    route=state.get("route"),
                    agent="response",
                )
            result = deps.provider.generate_text(
                system=spec.system_text(),
                user=_fact_sheet(state),
                temperature=spec.temperature,
                max_output_tokens=spec.max_output_tokens,
            )
            text = result.text.strip()
            if text:
                reply = text
                trace.add("llm_succeeded", data={"chars": len(text)})
            else:
                degraded.append("response_llm_empty")
                trace.add("llm_failed", status="degraded", message="empty completion")
        except LLMError as exc:
            degraded.append("response_llm_fallback")
            trace.add(
                "llm_failed",
                status="degraded",
                message=str(exc),
                data={"fallback": "deterministic template"},
            )

    if route == "search":
        reply = _with_relaxation_note(state, reply)
    return {
        "reply": reply,
        "trace": trace.finish(message=f"replied for route {route}"),
        "degraded": degraded,
        **(
            {"candidates": refinement_candidates, "candidate_total": refinement_total}
            if refinement_candidates is not None and refinement_total is not None
            else {}
        ),
    }
