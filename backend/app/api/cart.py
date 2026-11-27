"""Cart reads and the prepare / confirm / cancel approval flow.

There is deliberately no endpoint that changes the cart in one call.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.config import Settings, get_settings
from backend.app.db.models import CartAction, User
from backend.app.db.session import get_db
from backend.app.schemas.workspace import CartActionRequest, CartActionResponse, ConfirmRequest
from backend.app.services import cart as cart_service
from backend.app.services.cart_policy import CartActionError

router = APIRouter(prefix="/cart", tags=["cart"])

_STATUS = {
    "not_found": 404,
    "product_not_found": 404,
    "bad_token": 403,
    "expired": 410,
    "cancelled": 409,
    "already_committed": 409,
}


def _http(exc: CartActionError) -> HTTPException:
    return HTTPException(status_code=_STATUS.get(exc.code, 422), detail=exc.message)


def _response(
    record: CartAction, *, token: str | None = None, applied: bool | None = None
) -> CartActionResponse:
    return CartActionResponse(
        action_id=record.id,
        status=record.status,
        preview=record.preview,
        expires_at=record.expires_at,
        approval_token=token,
        result=record.result or None,
        applied=applied,
    )


@router.get("")
def read_cart(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    view = cart_service.get_cart_view(db, user.id)
    db.commit()  # the cart row is created lazily on first read
    return view


@router.post("/actions", response_model=CartActionResponse, status_code=201)
def prepare(
    payload: CartActionRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CartActionResponse:
    """Propose a change. The cart is untouched until it is confirmed with the token."""
    try:
        record, token = cart_service.prepare_action(
            db,
            user.id,
            action=payload.action,
            parent_asin=payload.parent_asin,
            quantity=payload.quantity,
            session_id=payload.session_id,
            ttl_seconds=settings.cart_action_ttl_seconds,
        )
    except CartActionError as exc:
        db.rollback()
        raise _http(exc) from exc
    db.commit()
    return _response(record, token=token)


@router.get("/actions/{action_id}", response_model=CartActionResponse)
def read_action(
    action_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartActionResponse:
    try:
        return _response(cart_service.get_action(db, user.id, action_id))
    except CartActionError as exc:
        raise _http(exc) from exc


@router.post("/actions/{action_id}/confirm", response_model=CartActionResponse)
def confirm(
    action_id: str,
    payload: ConfirmRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartActionResponse:
    """Approve a prepared change. Repeating this call is safe: it never applies twice."""
    try:
        record, applied = cart_service.confirm_action(db, user.id, action_id, payload.token)
    except CartActionError as exc:
        # Persist an expiry; roll back anything else so a refusal never leaves partial state.
        if exc.code == "expired":
            db.commit()
        else:
            db.rollback()
        raise _http(exc) from exc
    db.commit()
    return _response(record, applied=applied)


@router.post("/actions/{action_id}/cancel", response_model=CartActionResponse)
def cancel(
    action_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartActionResponse:
    try:
        record = cart_service.cancel_action(db, user.id, action_id)
    except CartActionError as exc:
        db.rollback()
        raise _http(exc) from exc
    db.commit()
    return _response(record)
