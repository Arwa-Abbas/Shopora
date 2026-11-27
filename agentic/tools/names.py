"""Canonical tool names.

Kept in its own dependency-free module so the prompt loader can validate a
prompt's ``allowed_tools`` without importing the registry, which pulls in
SQLAlchemy and the backend service layer. Prompt validation must stay cheap
enough to run at startup.
"""

from __future__ import annotations

#: Every tool an agent may be granted. A prompt naming anything else is a
#: configuration error and fails validation at load time.
TOOL_NAMES: tuple[str, ...] = (
    "search_catalog",
    "fetch_product",
    "get_product_reviews",
    "get_rating_summary",
    "view_cart",
    "prepare_cart_action",
    "commit_cart_action",
    "cancel_cart_action",
    "remember_preference",
    "forget_preference",
)
