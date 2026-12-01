"""Deterministic intent classification and constraint extraction.

This is the Router's fallback when no LLM provider is configured or a call
fails, and it is the reference behaviour routing tests assert against. Keeping
it a pure function of the message (no I/O, no model) means routing is
reproducible and measurable for the evaluation phase.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from agentic.memory.extract import extract_read_request

# Explicit, auditable keyword sets. Order of checks matters: cart and compare
# are narrow intents and are tested before the broad search intent.
_CART_TERMS = (
    "save it",
    "save this",
    "save that",
    "save these",
    "save those",
    "save them",
    "save all",
    "save the",
    "save for later",
    "saved items",
    "saved item",
    "my saved",
    "to saved",
    "in saved",
    "wishlist",
    "wish list",
    "unsave",
    "from saved",
    "add to cart",
    "add to my cart",
    "put in cart",
    "remove from cart",
    "remove from my cart",
    "delete from cart",
    "clear my cart",
    "clear cart",
    "empty my cart",
    "empty cart",
    "my cart",
    "in the cart",
    "view cart",
    "show cart",
    "checkout",
    "buy this",
    "buy it",
)
_WEB_TERMS = (
    "search the web",
    "search web",
    "search online",
    "search the internet",
    "on the web",
    "from the web",
    "on the internet",
    "from the internet",
    "from other stores",
    "from other websites",
    "other stores",
    "other websites",
    "online stores",
    "online store",
    "online shops",
    "web search",
    "live search",
    "live results",
    "live products",
    "find online",
    "look online",
    "buy online",
    "on google",
    "google for",
    "from websites",
    "from live websites",
)
_WEB_PHRASE_RE = re.compile(
    r"\b(?:please\s+)?(?:search|look|find|check|browse|shop)?\s*(?:for\s+)?"
    r"(?:it\s+)?(?:on|from|in|using|via)?\s*(?:the\s+)?(?:web|internet|online|google|live\s+(?:web|websites?|stores?)"
    r"|other\s+(?:stores|websites|sites)|websites?)\b",
    re.IGNORECASE,
)


def strip_web_terms(message: str) -> str:
    """Remove the "search the web" wording so only the product terms remain."""
    text = message
    for term in sorted(_WEB_TERMS, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(term)}\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b(?:also|too|please|live|for me|find me|show me)\b", " ", text, flags=re.IGNORECASE
    )
    return " ".join(text.split())


_CATALOG_TERMS = (
    "from the catalog",
    "in the catalog",
    "from our catalog",
    "from your catalog",
    "using the catalog",
    "search the catalog",
    "from the dataset",
    "in the dataset",
    "existing catalog",
    "from the existing catalog",
)


def mentions_catalog_source(message: str) -> bool:
    lowered = f" {message.lower()} "
    return any(re.search(rf"\b{re.escape(t)}\b", lowered) for t in _CATALOG_TERMS)


def mentions_web_source(message: str) -> bool:
    lowered = f" {message.lower()} "
    return any(re.search(rf"\b{re.escape(t)}\b", lowered) for t in _WEB_TERMS)


def strip_source_terms(message: str) -> str:
    """Remove "from the catalog" / "on the web" wording, leaving the shopping request."""
    text = message
    for term in sorted((*_CATALOG_TERMS, *_WEB_TERMS), key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(term)}\b", " ", text, flags=re.IGNORECASE)
    return " ".join(text.split())


_COMPARE_TERMS = (
    "compare",
    "comparison",
    "versus",
    " vs ",
    "which is better",
    "difference between",
)
#: The user wants us to *choose or rank* for them, not merely list matches.
#: Deliberately multi-word: a bare "best" in "best rated shoes" is a rating
#: filter on a search, not a request for a ranked recommendation.
_RECOMMEND_TERMS = (
    "recommend",
    "recommendation",
    "recommendations",
    "suggest",
    "suggestion",
    "which should i",
    "what should i",
    "which one should",
    "which do you",
    "what do you suggest",
    "help me choose",
    "help me pick",
    "best value",
    "best option",
    "best choice",
    "best pick",
    "top pick",
    "top picks",
    "value for money",
    "worth it",
    "which is best",
    "whats best",
    "what is best",
    "what's best",
    "should i buy",
    "should i get",
)

#: "which <product> should i buy" puts words between the cue words, so the
#: fixed phrases above cannot catch it. This does.
_RECOMMEND_RE = re.compile(
    r"\b(?:which|what)\b[^?.!]{0,60}?\bshould i\b"
    r"|\bshould i\s+(?:buy|get|pick|choose)\b"
    r"|\bwhich\b[^?.!]{0,60}?\b(?:is better value|is the best)\b",
    re.IGNORECASE,
)

_SMALLTALK_TERMS = (
    "hello",
    "hi",
    "hey",
    "thanks",
    "thank you",
    "who are you",
    "what can you do",
    "help me out",
)

#: Fashion nouns we recognise well enough to treat a bare mention as a search.
_CATEGORY_TERMS: dict[str, tuple[str, ...]] = {
    "shoes": (
        "shoe",
        "shoes",
        "sneaker",
        "sneakers",
        "boot",
        "boots",
        "sandal",
        "sandals",
        "heel",
        "heels",
        "loafer",
        "loafers",
        "trainer",
        "trainers",
    ),
    "dresses": ("dress", "dresses", "gown", "gowns"),
    "tops": (
        "shirt",
        "shirts",
        "t-shirt",
        "tshirt",
        "tee",
        "top",
        "tops",
        "blouse",
        "sweater",
        "hoodie",
        "hoodies",
        "sweatshirt",
    ),
    "outerwear": ("jacket", "jackets", "coat", "coats", "blazer", "parka"),
    "bottoms": (
        "jeans",
        "pant",
        "pants",
        "trouser",
        "trousers",
        "short",
        "shorts",
        "skirt",
        "skirts",
        "legging",
        "leggings",
    ),
    "bags": ("bag", "bags", "backpack", "purse", "handbag", "tote", "wallet"),
    "accessories": (
        "watch",
        "watches",
        "belt",
        "belts",
        "scarf",
        "hat",
        "cap",
        "sunglasses",
        "jewelry",
        "necklace",
        "earring",
        "earrings",
        "ring",
        "socks",
        "glove",
        "gloves",
    ),
}

#: Budget phrasing -> we take the number that follows.
_MAX_PRICE_RE = re.compile(
    r"(?:under|below|less than|cheaper than|within|max(?:imum)?|budget of|up to|no more than)"
    r"\s*(?:\$|usd|rs\.?|pkr)?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_MIN_PRICE_RE = re.compile(
    r"(?:over|above|more than|at least|starting at|min(?:imum)?)"
    r"\s*(?:\$|usd|rs\.?|pkr)?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_BETWEEN_RE = re.compile(
    r"between\s*(?:\$|usd)?\s*(\d+(?:\.\d{1,2})?)\s*(?:and|-|to)\s*(?:\$|usd)?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_RATING_RE = re.compile(
    r"(\d(?:\.\d)?)\s*(?:\+|or more|stars?\s*(?:and above|or more|\+)?|star)", re.IGNORECASE
)
_WELL_RATED_TERMS = (
    "good review",
    "good reviews",
    "well rated",
    "well-rated",
    "highly rated",
    "highly-rated",
    "best rated",
    "top rated",
    "top-rated",
    "good rating",
    "great reviews",
    "positive reviews",
)

#: Removed from the text before it becomes the catalog search query.
_NOISE_RE = re.compile(
    r"\b(?:find|show|search|look for|looking for|get|give|need|want|please|me|some|a|an|the|"
    r"any|good|best|nice|with|that|has|have|and|for|of|in|my|i|to|under|below|less|than|over|"
    r"above|more|at|least|between|up|no|budget|max|maximum|min|minimum|cheap|cheaper|within|"
    r"recommend|recommends|recommendation|recommendations|suggest|suggests|suggestion|"
    r"which|should|buy|pick|choose|worth|value|what|do|you|is|it|option|options|"
    r"reviews?|ratings?|stars?|rated|usd|pkr|rs)\b",
    re.IGNORECASE,
)
_PRICE_TOKEN_RE = re.compile(r"[\$]?\d+(?:\.\d{1,2})?\+?", re.IGNORECASE)


@dataclass(frozen=True)
class RuleDecision:
    route: str
    search_query: str = ""
    constraints: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""


def _contains(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def wants_recommendation(message: str) -> bool:
    """Does this message ask us to choose or rank, rather than just list?"""
    text = (message or "").strip()
    lowered = f" {text.lower()} "
    return bool(_contains(lowered, _RECOMMEND_TERMS) or _RECOMMEND_RE.search(text))


def extract_constraints(message: str) -> dict[str, Any]:
    """Pull hard constraints the user actually stated. Absent keys stay absent."""
    constraints: dict[str, Any] = {}

    between = _BETWEEN_RE.search(message)
    if between:
        low, high = sorted((float(between.group(1)), float(between.group(2))))
        constraints["min_price"] = low
        constraints["max_price"] = high
    else:
        max_match = _MAX_PRICE_RE.search(message)
        if max_match:
            constraints["max_price"] = float(max_match.group(1))
        min_match = _MIN_PRICE_RE.search(message)
        if min_match:
            constraints["min_price"] = float(min_match.group(1))

    lowered = message.lower()
    rating_match = _RATING_RE.search(message)
    if rating_match:
        value = float(rating_match.group(1))
        if 0 < value <= 5:
            constraints["min_rating"] = value
    elif _contains(lowered, _WELL_RATED_TERMS):
        constraints["min_rating"] = 4.0

    for category, terms in _CATEGORY_TERMS.items():
        if any(re.search(rf"\b{re.escape(term)}\b", lowered) for term in terms):
            constraints["category_hint"] = category
            break
    return constraints


def build_search_query(message: str) -> str:
    """Reduce a sentence to the product terms worth sending to full-text search."""
    text = _BETWEEN_RE.sub(" ", strip_source_terms(message))
    text = _MAX_PRICE_RE.sub(" ", text)
    text = _MIN_PRICE_RE.sub(" ", text)
    for term in _WELL_RATED_TERMS:
        text = re.sub(re.escape(term), " ", text, flags=re.IGNORECASE)
    text = _PRICE_TOKEN_RE.sub(" ", text)
    text = _NOISE_RE.sub(" ", text)
    text = re.sub(r"[^\w\s-]", " ", text)
    cleaned = " ".join(text.split())
    return cleaned.strip()


def _mentions_product(message: str) -> bool:
    lowered = message.lower()
    return any(
        re.search(rf"\b{re.escape(term)}\b", lowered)
        for terms in _CATEGORY_TERMS.values()
        for term in terms
    )


def classify(message: str) -> RuleDecision:
    """Classify one user message into a route with extracted constraints."""
    text = (message or "").strip()
    lowered = f" {text.lower()} "

    if not text:
        return RuleDecision(route="clarify", rationale="empty message")

    if extract_refinement(text):
        return RuleDecision(
            route="search",
            search_query=build_search_query(text),
            constraints=extract_constraints(text),
            rationale="refine previously shown candidates",
        )

    if extract_read_request(text):
        return RuleDecision(
            route="remember",
            search_query="",
            constraints={},
            rationale="stored preference question",
        )

    if _contains(lowered, _CART_TERMS):
        return RuleDecision(route="cart", rationale="cart keyword present")

    if _contains(lowered, _WEB_TERMS):
        stripped = strip_web_terms(text)
        web_query = build_search_query(stripped)
        if web_query:
            return RuleDecision(
                route="web",
                search_query=web_query,
                constraints=extract_constraints(text),
                rationale="web search requested",
            )

    if _contains(lowered, _COMPARE_TERMS):
        return RuleDecision(route="compare", rationale="comparison keyword present")

    constraints = extract_constraints(text)
    query = build_search_query(text)
    asks_for_a_pick = wants_recommendation(text)
    has_subject = _mentions_product(text) or bool(constraints)

    # "which should I buy" needs the full budget/review/ranking pipeline; a
    # bare "show me shoes" does not. Only route to recommend when there is also
    # something concrete to rank, otherwise ask what they are shopping for.
    if asks_for_a_pick and query and has_subject:
        return RuleDecision(
            route="recommend",
            search_query=query,
            constraints=constraints,
            rationale="recommendation intent with product terms",
        )

    # Asked to choose, but nothing concrete to choose between: ask first rather
    # than guessing a catalog query out of the phrasing.
    if asks_for_a_pick and not has_subject:
        return RuleDecision(
            route="clarify",
            constraints=constraints,
            rationale="recommendation intent without a product to rank",
        )

    # A greeting only counts as smalltalk while it names nothing to shop for,
    # so "hi, show me shoes" still searches. Checked before the generic
    # two-word search fallback, which would otherwise swallow "hello there".
    if _contains(lowered, _SMALLTALK_TERMS) and not has_subject:
        return RuleDecision(route="smalltalk", rationale="greeting or capability question")

    # A budget or a product noun is enough signal to search on.
    if query and (_mentions_product(text) or constraints or len(query.split()) >= 2):
        return RuleDecision(
            route="search",
            search_query=query,
            constraints=constraints,
            rationale="product terms detected",
        )

    return RuleDecision(
        route="clarify",
        constraints=constraints,
        rationale="not enough detail to search",
    )


_FOLLOW_UP_TERMS = (
    "another",
    "cheaper",
    "lower price",
    "more expensive",
    "higher rating",
    "different",
    "higher rated",
    "best rated",
    "top rated",
    "more like",
    "more options",
    "similar",
    "those",
    "them",
    "ones",
)

_GENERIC_FOLLOW_UP_WORDS = frozenset(
    {
        "another",
        "cheaper",
        "different",
        "higher",
        "more",
        "one",
        "ones",
        "options",
        "please",
        "rated",
        "similar",
        "them",
        "those",
    }
)

def extract_refinement(message: str) -> str | None:
    """Identify an ordering refinement of candidates already shown to the shopper."""
    text = re.sub(r"\b(?:please|thanks|thank you)\b", " ", (message or "").lower(), flags=re.IGNORECASE)
    text = " ".join(text.split())
    if re.search(r"\b(?:best rated|higher rating|higher rated|top rated)\b", text):
        return "rating_desc"
    if re.search(r"\b(?:more expensive|price descending|most expensive)\b", text):
        return "price_desc"
    if re.search(r"\b(?:cheaper|lower price|least expensive)\b", text):
        return "price_asc"
    return None

def is_follow_up(message: str) -> bool:
    lowered = message.lower()
    return any(term in lowered for term in _FOLLOW_UP_TERMS)


def classify_with_history(message: str, history: list[dict[str, Any]]) -> RuleDecision:
    """Resolve short search follow-ups from bounded, persisted conversation history."""
    current = classify(message)
    lowered = message.lower()
    is_follow_up = any(term in lowered for term in _FOLLOW_UP_TERMS)
    if current.route in {"cart", "compare", "smalltalk"} or not is_follow_up:
        return current

    previous: RuleDecision | None = None
    for item in reversed(history):
        if item.get("role") != "user":
            continue
        decision = classify(str(item.get("content", "")))
        if decision.route in {"search", "recommend", "web"}:
            previous = decision
            break
    if previous is None:
        return current

    current_terms = set(build_search_query(message).lower().split())
    query = current.search_query
    if not query or current_terms <= _GENERIC_FOLLOW_UP_WORDS:
        query = previous.search_query

    constraints = dict(previous.constraints)
    constraints.update(current.constraints)
    # A follow-up keeps its own intent: "which of those is best value" stays a
    # recommendation even though the product terms come from the earlier turn.
    keeps_pick_intent = current.route == "recommend" or wants_recommendation(message)
    return RuleDecision(
        route="recommend" if keeps_pick_intent else "search",
        search_query=query,
        constraints=constraints,
        rationale="elliptical follow-up resolved from conversation history",
    )
