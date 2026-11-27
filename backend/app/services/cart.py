"""Approval-gated cart (ADR-010): prepare -> explicit approval -> commit.

Nothing here mutates ``cart_items`` except :func:`confirm_action`, and that only after
:mod:`backend.app.services.cart_policy` has accepted the single-use token. Every other entry
point either reads the cart or creates a ``pending`` action that changes nothing by itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import Cart, CartAction, CartItem, Product
from backend.app.services import cart_policy as policy
from backend.app.services.cart_policy import CartActionError

PRICE_NOTE = "Prices are historical dataset observations, not live offers. There is no checkout."


def _now() -> datetime:
    return datetime.now(UTC)


def _get_cart(db: Session, user_id: str, *, lock: bool = False) -> Cart:
    statement = select(Cart).where(Cart.user_id == user_id)
    if lock:
        statement = statement.with_for_update()
    cart = db.scalars(statement).one_or_none()
    if cart is None:
        cart = Cart(id=str(uuid.uuid4()), user_id=user_id)
        db.add(cart)
        db.flush()
        if lock:  # re-select so the new row is locked for this transaction too
            cart = db.scalars(statement).one()
    return cart


def _quantities(db: Session, cart_id: str) -> dict[str, int]:
    rows = db.execute(
        select(CartItem.parent_asin, CartItem.quantity).where(CartItem.cart_id == cart_id)
    ).all()
    return {asin: int(quantity) for asin, quantity in rows}


def _price(value: Any) -> float | None:
    return None if value is None else float(value)


def get_cart_view(db: Session, user_id: str) -> dict[str, Any]:
    cart = _get_cart(db, user_id)
    rows = db.execute(
        select(CartItem, Product)
        .join(Product, Product.parent_asin == CartItem.parent_asin)
        .options(selectinload(Product.images))
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.added_at, CartItem.parent_asin)
    ).all()
    items, total, unpriced = [], 0.0, 0
    for item, product in rows:
        price = _price(product.historical_price)
        line = None if price is None else round(price * item.quantity, 2)
        if line is None:
            unpriced += 1
        else:
            total += line
        items.append(
            {
                "parent_asin": product.parent_asin,
                "title": product.title,
                "store": product.store,
                "main_category": product.main_category,
                "image_url": next(
                    (
                        i.thumb_url or i.large_url
                        for i in product.images or []
                        if i.thumb_url or i.large_url
                    ),
                    None,
                ),
                "average_rating": None
                if product.average_rating is None
                else float(product.average_rating),
                "quantity": item.quantity,
                "historical_price": price,
                "line_total": line,
                "price_unknown": price is None,
            }
        )
    return {
        "items": items,
        "item_count": sum(item["quantity"] for item in items),
        "total_historical_price": round(total, 2),
        "unpriced_items": unpriced,
        "price_note": PRICE_NOTE,
    }


def prepare_action(
    db: Session,
    user_id: str,
    *,
    action: str,
    parent_asin: str | None = None,
    quantity: int | None = None,
    session_id: str | None = None,
    ttl_seconds: int = 600,
    now: datetime | None = None,
) -> tuple[CartAction, str]:
    """Record a proposed change and return it with its one-time approval token.

    The cart is not modified. The action is validated against the current cart so a request
    that could never be applied (over a limit, unknown product) is refused up front.
    """
    action, asin, quantity = policy.validate_request(action, parent_asin, quantity)
    current = _quantities(db, _get_cart(db, user_id).id)
    product = None
    if asin is not None:
        product = db.get(Product, asin)
        if product is None:
            raise CartActionError("product_not_found", "That product is not in the catalog.")
        if action == "remove" and asin not in current:
            raise CartActionError("not_in_cart", "That product is not in your cart.")
    after = policy.apply_to_quantities(current, action, asin, quantity)

    issued = now or _now()
    token = policy.new_token()
    price = _price(product.historical_price) if product is not None else None
    record = CartAction(
        id=str(uuid.uuid4()),
        user_id=user_id,
        session_id=session_id,
        action=action,
        parent_asin=asin,
        quantity=quantity,
        token_hash=policy.hash_token(token),
        status="pending",
        preview={
            "action": action,
            "parent_asin": asin,
            "title": product.title if product is not None else None,
            "quantity_before": current.get(asin, 0) if asin else sum(current.values()),
            "quantity_after": after.get(asin, 0) if asin else 0,
            "historical_price": price,
            "price_unknown": product is not None and price is None,
            "cart_item_count_after": sum(after.values()),
            "price_note": PRICE_NOTE,
        },
        result={},
        expires_at=issued + timedelta(seconds=ttl_seconds),
    )
    db.add(record)
    db.flush()
    return record, token


def get_action(db: Session, user_id: str, action_id: str) -> CartAction:
    record = db.get(CartAction, action_id)
    if record is None or record.user_id != user_id:
        raise CartActionError("not_found", "Cart action not found.")
    return record


def confirm_action(
    db: Session,
    user_id: str,
    action_id: str,
    token: str,
    *,
    now: datetime | None = None,
) -> tuple[CartAction, bool]:
    """Apply an approved action. Returns ``(action, applied)``; ``applied`` is False on a replay."""
    moment = now or _now()
    record = db.scalars(
        select(CartAction).where(CartAction.id == action_id).with_for_update()
    ).one_or_none()
    if record is None:
        raise CartActionError("not_found", "Cart action not found.")
    decision = policy.evaluate_confirmation(
        status=record.status,
        owner_id=record.user_id,
        user_id=user_id,
        stored_token_hash=record.token_hash,
        presented_token=token,
        expires_at=record.expires_at,
        now=moment,
    )
    if decision == "replay":
        return record, False
    if decision == "expire":
        record.status = "expired"
        record.resolved_at = moment
        db.flush()
        raise CartActionError("expired", "This approval expired. Ask for the change again.")

    cart = _get_cart(db, user_id, lock=True)
    current = _quantities(db, cart.id)
    after = policy.apply_to_quantities(current, record.action, record.parent_asin, record.quantity)
    for asin in set(current) - set(after):
        db.execute(
            delete(CartItem).where(CartItem.cart_id == cart.id, CartItem.parent_asin == asin)
        )
    for asin, quantity in after.items():
        if asin not in current:
            db.add(
                CartItem(id=str(uuid.uuid4()), cart_id=cart.id, parent_asin=asin, quantity=quantity)
            )
        elif current[asin] != quantity:
            row = db.scalars(
                select(CartItem).where(CartItem.cart_id == cart.id, CartItem.parent_asin == asin)
            ).one()
            row.quantity = quantity
    cart.updated_at = moment
    db.flush()
    record.status = "committed"
    record.resolved_at = moment
    record.result = get_cart_view(db, user_id)
    db.flush()
    return record, True


def cancel_action(
    db: Session, user_id: str, action_id: str, *, now: datetime | None = None
) -> CartAction:
    record = db.scalars(
        select(CartAction).where(CartAction.id == action_id).with_for_update()
    ).one_or_none()
    if record is None or record.user_id != user_id:
        raise CartActionError("not_found", "Cart action not found.")
    if record.status == "committed":
        raise CartActionError("already_committed", "This change was already applied.")
    if record.status == "pending":
        record.status = "cancelled"
        record.resolved_at = now or _now()
        db.flush()
    return record
