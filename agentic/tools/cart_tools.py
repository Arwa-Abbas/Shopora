"""Typed cart tool adapters for the Cart agent.

Same contract as the catalog and review adapters: agents never touch SQL or the ORM, and
every rule lives in `backend.app.services.cart` (the code REST uses). The important
difference is what is *absent*: there is no tool that changes the cart in one step. An agent
can ``prepare`` a change, and only ``commit`` it with the single-use token that ``prepare``
returned, which the graph releases only after a human approves.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend.app.services import cart as cart_service
from backend.app.services import saved as saved_service
from backend.app.services.cart_policy import CartActionError
from backend.app.services.saved import SavedError


class CartToolError(Exception):
    """A cart refusal with a stable code and a message that is safe to show the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CartTools:
    #: user_id -> cart view (items, quantities, historical totals)
    view: Callable[[str], dict[str, Any]]
    #: (user_id, action, parent_asin, quantity, session_id) -> (action payload, approval token)
    prepare: Callable[..., tuple[dict[str, Any], str]]
    #: (user_id, action_id, token) -> {"applied": bool, "cart": view, "preview": preview}
    commit: Callable[[str, str, str], dict[str, Any]]
    #: (user_id, action_id) -> None
    cancel: Callable[[str, str], None]
    #: Saved items are the person's own bookmarks, not a purchase, so these need no approval.
    #: (user_id, parent_asin) -> saved item
    save: Callable[[str, str], dict[str, Any]] | None = None
    #: (user_id, parent_asin) -> None
    unsave: Callable[[str, str], None] | None = None
    #: user_id -> saved items, newest first
    saved: Callable[[str], list[dict[str, Any]]] | None = None


def _guard(operation: Callable[[], Any]) -> Any:
    try:
        return operation()
    except CartActionError as exc:
        raise CartToolError(exc.code, exc.message) from exc


def bind_cart_tools(db: Session, *, ttl_seconds: int = 600) -> CartTools:
    """Bind the cart services to a request-scoped session."""

    def view(user_id: str) -> dict[str, Any]:
        return cart_service.get_cart_view(db, user_id)

    def prepare(
        user_id: str,
        *,
        action: str,
        parent_asin: str | None = None,
        quantity: int | None = None,
        session_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        record, token = _guard(
            lambda: cart_service.prepare_action(
                db,
                user_id,
                action=action,
                parent_asin=parent_asin,
                quantity=quantity,
                session_id=session_id,
                ttl_seconds=ttl_seconds,
            )
        )
        payload = {
            "action_id": record.id,
            "preview": record.preview,
            "expires_at": record.expires_at.isoformat(),
        }
        return payload, token

    def commit(user_id: str, action_id: str, token: str) -> dict[str, Any]:
        record, applied = _guard(lambda: cart_service.confirm_action(db, user_id, action_id, token))
        return {"applied": applied, "cart": record.result, "preview": record.preview}

    def cancel(user_id: str, action_id: str) -> None:
        _guard(lambda: cart_service.cancel_action(db, user_id, action_id))

    def save(user_id: str, parent_asin: str) -> dict[str, Any]:
        try:
            return saved_service.save_item(db, user_id, parent_asin)
        except SavedError as exc:
            raise CartToolError(exc.code, str(exc)) from exc

    def unsave(user_id: str, parent_asin: str) -> None:
        saved_service.unsave_item(db, user_id, parent_asin)

    def saved(user_id: str) -> list[dict[str, Any]]:
        return saved_service.list_saved(db, user_id)

    return CartTools(
        view=view,
        prepare=prepare,
        commit=commit,
        cancel=cancel,
        save=save,
        unsave=unsave,
        saved=saved,
    )
