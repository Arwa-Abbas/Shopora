"""Memory tool adapters: read and write the signed-in user's preferences.

The same whitelist and validation the Memory page uses (`preferences` service), so a
preference said in chat can never be something the Memory page would refuse.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend.app.services import preferences as preference_service


class MemoryToolError(Exception):
    """A preference was refused by validation, with a message safe to show the user."""


@dataclass(frozen=True)
class MemoryTools:
    #: user_id -> preferences
    get: Callable[[str], dict[str, Any]]
    #: (user_id, key, value) -> stored value. List keys are merged with what is stored.
    remember: Callable[[str, str, Any], Any]
    #: (user_id, key) -> whether something was removed
    forget: Callable[[str, str], bool]


def bind_memory_tools(db: Session) -> MemoryTools:
    def get(user_id: str) -> dict[str, Any]:
        return preference_service.get_preferences(db, user_id)

    def remember(user_id: str, key: str, value: Any) -> Any:
        if key in preference_service.LIST_KEYS:
            existing = preference_service.get_preferences(db, user_id).get(key, [])
            merged = [*existing]
            for item in value:
                if item.lower() not in (seen.lower() for seen in merged):
                    merged.append(item)
            value = merged
        try:
            return preference_service.set_preference(db, user_id, key, value, source="chat").value
        except preference_service.PreferenceError as exc:
            raise MemoryToolError(str(exc)) from exc

    def forget(user_id: str, key: str) -> bool:
        return preference_service.delete_preference(db, user_id, key)

    return MemoryTools(get=get, remember=remember, forget=forget)
