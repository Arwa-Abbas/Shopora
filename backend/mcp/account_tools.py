"""User-scoped MCP operations: preferences and the approval-gated cart.

The catalog tools in `backend.mcp.tools` are anonymous and read-only. These are not: they act
for one signed-in person, so every function takes the ``user_id`` the server resolved from a
verified token. A model never supplies a user id, so one user cannot name another.

The cart keeps the same safety rules the chat flow has (ADR-020), because it calls the same
service layer rather than re-implementing it:

* ``prepare_cart_action`` only records a proposal. The cart is unchanged.
* ``commit_cart_action`` needs the action id *and* the single-use approval token, applies the
  change once, and a replay returns the first outcome.
* The token is bound to the user, expires, and is stored only as a hash.

Over MCP the human gate is the client's own tool-approval prompt: ``commit_cart_action`` is
annotated as destructive so a compliant client asks the person before it runs. The dashboard
chat is the stricter path, where the token never leaves the server.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from backend.app.services import cart as cart_service
from backend.app.services import preferences as preference_service
from backend.app.services.cart_policy import CartActionError
from backend.mcp.tools import ToolInputError, _identifier


def _action_id(value: str) -> str:
    candidate = (value or "").strip()
    if not _ACTION_ID.fullmatch(candidate):
        raise ToolInputError("action_id is not valid")
    return candidate


SIGN_IN_MESSAGE = (
    "This tool acts for a signed-in user. Start the MCP server with SHOPORA_MCP_TOKEN set to "
    "a token from POST /api/auth/login."
)


_ACTION_ID = re.compile(r"^[A-Za-z0-9-]{1,40}$")


class ToolAuthError(PermissionError):
    """No verified user is bound to this MCP server."""


def _guard(operation: Any) -> Any:
    try:
        return operation()
    except CartActionError as exc:
        raise ToolInputError(f"{exc.code}: {exc.message}") from exc
    except preference_service.PreferenceError as exc:
        raise ToolInputError(str(exc)) from exc


def get_user_preferences(db: Session, *, user_id: str) -> dict[str, Any]:
    """The person's saved preferences (sizes, budget, favourite stores and so on)."""
    return {
        "preferences": preference_service.get_preferences(db, user_id),
        "allowed_keys": list(preference_service.PREFERENCE_KEYS),
    }


def set_user_preference(db: Session, *, user_id: str, key: str, value: Any) -> dict[str, Any]:
    """Save one whitelisted preference. List keys are merged, never silently replaced."""
    if key in preference_service.LIST_KEYS:
        existing = preference_service.get_preferences(db, user_id).get(key, [])
        incoming = value if isinstance(value, list) else [value]
        value = [*existing, *[item for item in incoming if item not in existing]]
    row = _guard(lambda: preference_service.set_preference(db, user_id, key, value, source="chat"))
    return {"saved": True, "key": row.key, "value": row.value}


def view_cart(db: Session, *, user_id: str) -> dict[str, Any]:
    """The person's cart with historical prices."""
    return cart_service.get_cart_view(db, user_id)


def prepare_cart_action(
    db: Session,
    *,
    user_id: str,
    action: str,
    parent_asin: str | None = None,
    quantity: int | None = None,
    ttl_seconds: int = 600,
) -> dict[str, Any]:
    """Propose a cart change. Nothing is applied until ``commit_cart_action``."""
    asin = _identifier(parent_asin) if parent_asin else None
    record, token = _guard(
        lambda: cart_service.prepare_action(
            db,
            user_id,
            action=action,
            parent_asin=asin,
            quantity=quantity,
            ttl_seconds=ttl_seconds,
        )
    )
    return {
        "status": "awaiting_confirmation",
        "action_id": record.id,
        "preview": record.preview,
        "expires_at": record.expires_at.isoformat(),
        "approval_token": token,
        "note": "The cart is unchanged. Show the preview to the person and only commit "
        "after they confirm.",
    }


def commit_cart_action(
    db: Session, *, user_id: str, action_id: str, approval_token: str
) -> dict[str, Any]:
    """Apply a prepared change once, with its approval token."""
    action_id = _action_id(action_id)
    if not approval_token or len(approval_token) > 200:
        raise ToolInputError("approval_token is required")
    record, applied = _guard(
        lambda: cart_service.confirm_action(db, user_id, action_id, approval_token)
    )
    return {"applied": applied, "preview": record.preview, "cart": record.result}


def cancel_cart_action(db: Session, *, user_id: str, action_id: str) -> dict[str, Any]:
    """Withdraw a prepared change so it can never be applied."""
    action_id = _action_id(action_id)
    _guard(lambda: cart_service.cancel_action(db, user_id, action_id))
    return {"cancelled": True, "action_id": action_id}
