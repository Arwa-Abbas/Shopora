"""Pure rules for the approval-gated cart (ADR-010).

No database, no clock of its own: every decision is a function of its arguments, so the
security properties are unit-testable in isolation. The service layer is glue around this.

Guarantees enforced here:

* A change is never applied without the single-use token issued when it was prepared.
* The token is bound to one user; another user cannot even learn the action exists.
* A token expires, and expiry is decided on the server clock.
* Confirming twice never applies the change twice: a replay returns the first outcome.
* A cancelled or expired action can never be committed later.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime
from typing import Literal

ACTIONS = ("add", "remove", "set_quantity", "clear")
MAX_QUANTITY_PER_ITEM = 10
MAX_DISTINCT_ITEMS = 50
_ASIN = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


class CartActionError(Exception):
    """A refusal with a stable machine code the API maps to an HTTP status."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validate_request(
    action: str, parent_asin: str | None, quantity: int | None
) -> tuple[str, str | None, int | None]:
    """Normalise a model- or user-supplied request, or refuse it."""
    if action not in ACTIONS:
        raise CartActionError("invalid", f"action must be one of {', '.join(ACTIONS)}")
    if action == "clear":
        return action, None, None
    asin = (parent_asin or "").strip()
    if not _ASIN.fullmatch(asin):
        raise CartActionError("invalid", "parent_asin must be 1-20 letters, digits, '-' or '_'")
    if action == "remove":
        return action, asin, None
    if action == "add" and quantity is None:
        quantity = 1
    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or not 1 <= quantity <= MAX_QUANTITY_PER_ITEM
    ):
        raise CartActionError(
            "invalid", f"quantity must be an integer from 1 to {MAX_QUANTITY_PER_ITEM}"
        )
    return action, asin, quantity


def apply_to_quantities(
    current: dict[str, int], action: str, parent_asin: str | None, quantity: int | None
) -> dict[str, int]:
    """Return the cart after the action, without mutating ``current``."""
    after = dict(current)
    if action == "clear":
        return {}
    assert parent_asin is not None
    if action == "remove":
        after.pop(parent_asin, None)
        return after
    assert quantity is not None
    target = after.get(parent_asin, 0) + quantity if action == "add" else quantity
    if target > MAX_QUANTITY_PER_ITEM:
        raise CartActionError(
            "quantity_limit",
            f"A cart can hold at most {MAX_QUANTITY_PER_ITEM} of one product.",
        )
    if parent_asin not in after and len(after) >= MAX_DISTINCT_ITEMS:
        raise CartActionError(
            "cart_full", f"A cart can hold at most {MAX_DISTINCT_ITEMS} different products."
        )
    after[parent_asin] = target
    return after


def evaluate_confirmation(
    *,
    status: str,
    owner_id: str,
    user_id: str,
    stored_token_hash: str,
    presented_token: str,
    expires_at: datetime,
    now: datetime,
) -> Literal["apply", "replay", "expire"]:
    """Decide what confirming an action should do.

    ``"apply"`` means commit it now; ``"replay"`` means it was already committed (return the
    stored outcome, change nothing); ``"expire"`` means the caller should mark it expired and
    then refuse. Everything else raises.
    """
    if owner_id != user_id:
        # Same answer as a missing action, so ids cannot be probed across users.
        raise CartActionError("not_found", "Cart action not found.")
    if not hmac.compare_digest(stored_token_hash, hash_token(presented_token or "")):
        raise CartActionError("bad_token", "The approval token is not valid for this action.")
    if status == "committed":
        return "replay"
    if status == "cancelled":
        raise CartActionError("cancelled", "This cart action was cancelled.")
    if status == "expired" or now >= expires_at:
        return "expire"
    return "apply"
