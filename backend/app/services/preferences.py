"""Explicit user preferences: the memory layer.

Only whitelisted keys are accepted, each with a strict shape, so memory cannot become a
dumping ground for arbitrary model output. Keys match what the Recommendation agent's
ranking already reads (``categories``, ``stores``, ``avoid``) plus budget and rating defaults.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.db.models import UserPreference

MAX_LIST_ITEMS = 10
MAX_ITEM_CHARS = 60
MAX_NOTE_CHARS = 300
LIST_KEYS = ("categories", "stores", "avoid", "sizes", "colors")
PREFERENCE_KEYS = (*LIST_KEYS, "max_price", "min_rating", "style_notes")


class PreferenceError(ValueError):
    pass


def validate_preference(key: str, value: Any) -> Any:
    """Return the cleaned value for ``key`` or raise :class:`PreferenceError`."""
    if key not in PREFERENCE_KEYS:
        raise PreferenceError(f"Unknown preference '{key}'. Allowed: {', '.join(PREFERENCE_KEYS)}")
    if key in LIST_KEYS:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise PreferenceError(f"{key} must be a list of text values")
        cleaned = []
        for item in value:
            text = " ".join(item.split())
            if not text:
                continue
            if len(text) > MAX_ITEM_CHARS:
                raise PreferenceError(f"{key} items must be at most {MAX_ITEM_CHARS} characters")
            if text.lower() not in (seen.lower() for seen in cleaned):
                cleaned.append(text)
        if len(cleaned) > MAX_LIST_ITEMS:
            raise PreferenceError(f"{key} can hold at most {MAX_LIST_ITEMS} values")
        return cleaned
    if key in ("max_price", "min_rating"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise PreferenceError(f"{key} must be a number")
        if key == "max_price" and not 0 < value <= 1_000_000:
            raise PreferenceError("max_price must be greater than 0")
        if key == "min_rating" and not 0 <= value <= 5:
            raise PreferenceError("min_rating must be between 0 and 5")
        return float(value)
    if not isinstance(value, str):
        raise PreferenceError("style_notes must be text")
    note = " ".join(value.split())
    if len(note) > MAX_NOTE_CHARS:
        raise PreferenceError(f"style_notes must be at most {MAX_NOTE_CHARS} characters")
    return note


def get_preferences(db: Session, user_id: str) -> dict[str, Any]:
    rows = db.scalars(select(UserPreference).where(UserPreference.user_id == user_id)).all()
    return {row.key: row.value for row in rows}


def list_preference_rows(db: Session, user_id: str) -> list[UserPreference]:
    return list(
        db.scalars(
            select(UserPreference)
            .where(UserPreference.user_id == user_id)
            .order_by(UserPreference.key)
        ).all()
    )


def set_preference(
    db: Session, user_id: str, key: str, value: Any, *, source: str = "user"
) -> UserPreference:
    cleaned = validate_preference(key, value)
    row = db.get(UserPreference, (user_id, key))
    if row is None:
        row = UserPreference(user_id=user_id, key=key, value=cleaned, source=source)
        db.add(row)
    else:
        row.value = cleaned
        row.source = source
    db.flush()
    return row


def delete_preference(db: Session, user_id: str, key: str) -> bool:
    result = db.execute(
        delete(UserPreference).where(UserPreference.user_id == user_id, UserPreference.key == key)
    )
    return bool(result.rowcount)


def clear_preferences(db: Session, user_id: str) -> int:
    return int(
        db.execute(delete(UserPreference).where(UserPreference.user_id == user_id)).rowcount or 0
    )
