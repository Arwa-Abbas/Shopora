"""Saved items: a user's shortlist of catalog products."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import Product, SavedItem

MAX_SAVED = 200


class SavedError(ValueError):
    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


def _thumbnail(product: Product) -> str | None:
    for image in product.images or []:
        if image.thumb_url or image.large_url:
            return image.thumb_url or image.large_url
    return None


def _number(value: Any) -> float | None:
    return None if value is None else float(value)


def to_item(saved: SavedItem, product: Product) -> dict[str, Any]:
    return {
        "parent_asin": product.parent_asin,
        "title": product.title,
        "store": product.store,
        "main_category": product.main_category,
        "historical_price": _number(product.historical_price),
        "price_unknown": product.historical_price is None,
        "average_rating": _number(product.average_rating),
        "rating_number": product.rating_number,
        "image_url": _thumbnail(product),
        "saved_at": saved.saved_at,
    }


def list_saved(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(SavedItem, Product)
        .join(Product, Product.parent_asin == SavedItem.parent_asin)
        .where(SavedItem.user_id == user_id)
        .options(selectinload(Product.images))
        .order_by(SavedItem.saved_at.desc(), SavedItem.parent_asin)
    ).all()
    return [to_item(saved, product) for saved, product in rows]


def save_item(db: Session, user_id: str, parent_asin: str) -> dict[str, Any]:
    """Idempotent: saving something already saved changes nothing and succeeds."""
    product = db.scalars(
        select(Product)
        .where(Product.parent_asin == parent_asin)
        .options(selectinload(Product.images))
    ).one_or_none()
    if product is None:
        raise SavedError("That product is not in the catalog.", "product_not_found")
    saved = db.get(SavedItem, (user_id, parent_asin))
    if saved is None:
        count = db.execute(
            select(func.count()).select_from(SavedItem).where(SavedItem.user_id == user_id)
        ).scalar_one()
        if count >= MAX_SAVED:
            raise SavedError(f"You can save at most {MAX_SAVED} items.", "limit")
        saved = SavedItem(user_id=user_id, parent_asin=parent_asin)
        db.add(saved)
        db.flush()
        db.refresh(saved)
    return to_item(saved, product)


def unsave_item(db: Session, user_id: str, parent_asin: str) -> None:
    """Idempotent: removing something that is not saved is not an error."""
    saved = db.get(SavedItem, (user_id, parent_asin))
    if saved is not None:
        db.delete(saved)
        db.flush()
