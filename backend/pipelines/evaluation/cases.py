"""Labelled cases for the evaluation harness.

Labels are written from the shopper's intent, not tuned to whatever the rules return, so a
miss is reported as a miss. Edit freely: the harness reads these lists and nothing else.
"""

from __future__ import annotations

from typing import Any

# --------------------------------------------------------------------------- retrieval
# A retrieved product counts as relevant when its title contains one of the keywords. This is a
# transparent proxy for human relevance judgments (see docs/evaluation.md for its limits).
RETRIEVAL_CASES: list[dict[str, Any]] = [
    {"query": "running shoes", "keywords": ["running shoe", "sneaker", "runner", "trainer"]},
    {"query": "summer dress", "keywords": ["dress"]},
    {"query": "leather wallet", "keywords": ["wallet"]},
    {"query": "women's jeans", "keywords": ["jean", "denim"]},
    {"query": "winter jacket", "keywords": ["jacket", "coat", "parka"]},
    {"query": "sunglasses", "keywords": ["sunglass"]},
    {"query": "backpack", "keywords": ["backpack"]},
    {"query": "wrist watch", "keywords": ["watch"]},
    {"query": "wool socks", "keywords": ["sock"]},
    {"query": "yoga leggings", "keywords": ["legging", "yoga"]},
    {"query": "baseball cap", "keywords": ["cap", "hat"]},
    {"query": "handbag", "keywords": ["handbag", "purse", "tote", "bag"]},
]

# --------------------------------------------------------------------- recommendation
# (message, hard constraints the user stated). Picks are checked against those constraints.
RECOMMENDATION_CASES: list[dict[str, Any]] = [
    {"message": "Which dress should I buy under $40 from the catalog?", "max_price": 40.0},
    {"message": "Which shoes should I buy under $60 from the catalog?", "max_price": 60.0},
    {"message": "Which watch band should I buy under $15 from the catalog?", "max_price": 15.0},
    {"message": "What jeans do you recommend rated 4 stars or more from the catalog?",
     "min_rating": 4.0},
    {"message": "Which bag should I buy under $30 rated 4 stars or more from the catalog?",
     "max_price": 30.0, "min_rating": 4.0},
]  # fmt: skip
#: A stored budget must shape a search that does not state one.
PREFERENCE_BUDGET = 30.0
PREFERENCE_MESSAGE = "Which shirt should I buy from the catalog?"

# ------------------------------------------------------------------------------ routing
# Required and optional agents (graph nodes) per route; any node outside both is an
# over-activation. The Router must activate only the agents a query needs.
EXPECTED_NODES: dict[str, dict[str, set[str]]] = {
    "search": {
        "required": {"router", "catalog", "response"},
        "optional": {"search_critic"},
    },
    "recommend": {
        "required": {"router", "catalog", "budget", "review", "recommendation", "response"},
        "optional": {"search_critic"},
    },
    "compare": {"required": {"router", "compare", "response"}, "optional": set()},
    "cart": {
        "required": {"router", "cart_prepare", "response"},
        "optional": {"cart_approval"},
    },
    "web": {
        "required": {"router", "web_discovery", "response"},
        "optional": {"budget", "recommendation"},
    },
    "remember": {"required": {"router", "memory_update", "response"}, "optional": set()},
    "smalltalk": {"required": {"router", "response"}, "optional": set()},
    "clarify": {"required": {"router", "response"}, "optional": set()},
    "ask_source": {"required": {"router", "response"}, "optional": set()},
}

_SNEAKERS_TURN = [
    {"role": "user", "content": "show me sneakers from the catalog", "route": None},
    {"role": "assistant", "content": "Here are sneakers.", "route": "search"},
]

ROUTING_CASES: list[dict[str, Any]] = [
    # catalog search (source named, so the source question is not asked)
    {"message": "show me comfortable sneakers from the catalog", "route": "search"},
    {"message": "find black leather boots from the catalog", "route": "search"},
    {"message": "I'm looking for a wallet in the catalog", "route": "search"},
    {"message": "red dresses under $40 from the catalog", "route": "search"},
    {"message": "cheaper ones", "history": _SNEAKERS_TURN, "route": "search"},
    # the source question for a plain search
    {"message": "find me a summer dress", "route": "ask_source"},
    {"message": "show me winter coats", "route": "ask_source"},
    # live web
    {"message": "search the web for red dresses", "route": "web"},
    {"message": "find a wedding dress under 100 dollars on the web", "route": "web"},
    # ranked recommendation
    {
        "message": "which running shoes should I buy under $60 from the catalog?",
        "route": "recommend",
    },
    {"message": "what do you recommend for a winter coat from the catalog", "route": "recommend"},
    {
        "message": "which sneakers are the best value under $80 from the catalog",
        "route": "recommend",
    },
    # comparison
    {"message": "compare the first and second", "route": "compare"},
    {"message": "which is better, the first or the third?", "route": "compare"},
    {"message": "what is the difference between these two", "route": "compare"},
    # cart and saved items
    {"message": "add the second one to my cart", "route": "cart"},
    {"message": "show my cart", "route": "cart"},
    {"message": "remove the first item from my cart", "route": "cart"},
    {"message": "save the first one", "route": "cart"},
    {"message": "show my saved items", "route": "cart"},
    {"message": "clear my cart", "route": "cart"},
    # memory
    {"message": "I wear size M", "route": "remember"},
    {"message": "my budget is usually $80", "route": "remember"},
    {"message": "I hate polyester", "route": "remember"},
    {"message": "forget my sizes", "route": "remember"},
    # conversation
    {"message": "hi", "route": "smalltalk"},
    {"message": "thanks!", "route": "smalltalk"},
    {"message": "what can you do?", "route": "smalltalk"},
    # a request that mentions a size is still a request, not a preference statement
    {"message": "find me size M jeans from the catalog", "route": "search"},
]

# --------------------------------------------------------------------------- tool calls
# MCP tool calls run through a real in-memory MCP client. ``expect`` is "ok" for a valid call
# and "refused" for input the tool contract must reject cleanly (an error result, no crash).
# Arguments may use the placeholders {asin}, {token}, {action_id}.
TOOL_CASES: list[dict[str, Any]] = [
    {"name": "search_products", "args": {"query": "dress", "page_size": 5}, "expect": "ok"},
    {"name": "search_products", "args": {"query": "shoes", "max_price": 50, "min_rating": 4},
     "expect": "ok"},
    {"name": "search_products", "args": {"query": "x", "min_price": 90, "max_price": 10},
     "expect": "refused"},
    {"name": "search_products", "args": {"query": "x", "page_size": 500}, "expect": "refused"},
    {"name": "get_catalog_filters", "args": {}, "expect": "ok"},
    {"name": "get_product_details", "args": {"parent_asin": "{asin}"}, "expect": "ok"},
    {"name": "get_product_details", "args": {"parent_asin": "bad id; DROP TABLE"},
     "expect": "refused"},
    {"name": "get_product_reviews", "args": {"parent_asin": "{asin}", "limit": 5}, "expect": "ok"},
    {"name": "get_product_reviews", "args": {"parent_asin": "{asin}", "limit": 999},
     "expect": "refused"},
    {"name": "set_user_preference", "args": {"key": "sizes", "value": ["M"]}, "expect": "ok"},
    {"name": "set_user_preference", "args": {"key": "password", "value": "x"},
     "expect": "refused"},
    {"name": "get_user_preferences", "args": {}, "expect": "ok"},
    {"name": "view_cart", "args": {}, "expect": "ok"},
    {"name": "prepare_cart_action", "args": {"action": "add", "parent_asin": "{asin}"},
     "expect": "ok", "save": "prepared"},
    {"name": "commit_cart_action", "args": {"action_id": "{action_id}", "approval_token": "wrong"},
     "expect": "refused"},
    {"name": "commit_cart_action",
     "args": {"action_id": "{action_id}", "approval_token": "{token}"}, "expect": "ok"},
    {"name": "prepare_cart_action", "args": {"action": "add", "parent_asin": "NOTAPRODUCT"},
     "expect": "refused"},
]  # fmt: skip

# ----------------------------------------------------------------------------- latency
LATENCY_MESSAGES: dict[str, list[str]] = {
    "search": [
        "show me dresses from the catalog",
        "find leather wallets from the catalog",
        "show me sneakers from the catalog",
    ],
    "recommend": [
        "which dress should I buy from the catalog?",
        "which shoes should I buy under $60 from the catalog?",
        "what jeans do you recommend from the catalog?",
    ],
}
