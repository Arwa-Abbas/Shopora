"""Shopping missions: persisted goals with a brief, a status and hard constraints.

A mission is the user's own record, not agent output. Its constraints use the same keys and
validation as saved preferences (plus ``min_price``), so a mission can be turned into a search
without a second vocabulary, and a model-written value cannot smuggle in an unknown key.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.db.models import Mission
from backend.app.services.preferences import PREFERENCE_KEYS, PreferenceError, validate_preference

STATUSES = ("draft", "active", "paused", "done")
MAX_MISSIONS = 50
MAX_TITLE_CHARS = 200
MAX_BRIEF_CHARS = 2000
CONSTRAINT_KEYS = (*PREFERENCE_KEYS, "min_price")


class MissionError(ValueError):
    """The request breaks a mission rule; the message is safe to show the user."""

    def __init__(self, message: str, code: str = "invalid") -> None:
        super().__init__(message)
        self.code = code


def validate_title(title: Any) -> str:
    cleaned = " ".join(str(title or "").split())
    if not cleaned:
        raise MissionError("A mission needs a title.")
    if len(cleaned) > MAX_TITLE_CHARS:
        raise MissionError(f"Title must be at most {MAX_TITLE_CHARS} characters.")
    return cleaned


def validate_brief(brief: Any) -> str | None:
    if brief is None:
        return None
    if not isinstance(brief, str):
        raise MissionError("brief must be text")
    cleaned = brief.strip()
    if len(cleaned) > MAX_BRIEF_CHARS:
        raise MissionError(f"Brief must be at most {MAX_BRIEF_CHARS} characters.")
    return cleaned or None


def validate_status(status: Any) -> str:
    if status not in STATUSES:
        raise MissionError(f"status must be one of {', '.join(STATUSES)}")
    return status


def validate_constraints(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise MissionError("constraints must be an object")
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in CONSTRAINT_KEYS:
            raise MissionError(f"Unknown constraint '{key}'. Allowed: {', '.join(CONSTRAINT_KEYS)}")
        if key == "min_price":
            if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
                raise MissionError("min_price must be a number from 0")
            cleaned[key] = float(value)
            continue
        try:
            cleaned[key] = validate_preference(key, value)
        except PreferenceError as exc:
            raise MissionError(str(exc)) from exc
    low, high = cleaned.get("min_price"), cleaned.get("max_price")
    if low is not None and high is not None and low > high:
        raise MissionError("min_price cannot exceed max_price")
    return cleaned


def list_missions(db: Session, user_id: str) -> list[Mission]:
    return list(
        db.scalars(
            select(Mission).where(Mission.user_id == user_id).order_by(Mission.created_at.desc())
        ).all()
    )


def get_mission(db: Session, user_id: str, mission_id: str) -> Mission | None:
    mission = db.get(Mission, mission_id)
    # A mission that exists but belongs to someone else is indistinguishable from a missing one.
    return mission if mission is not None and mission.user_id == user_id else None


def create_mission(
    db: Session,
    user_id: str,
    *,
    title: Any,
    brief: Any = None,
    status: Any = "draft",
    constraints: Any = None,
) -> Mission:
    count = db.execute(
        select(func.count()).select_from(Mission).where(Mission.user_id == user_id)
    ).scalar_one()
    if count >= MAX_MISSIONS:
        raise MissionError(f"You can keep at most {MAX_MISSIONS} missions.", "limit")
    mission = Mission(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=validate_title(title),
        brief=validate_brief(brief),
        status=validate_status(status),
        constraints=validate_constraints(constraints or {}),
    )
    db.add(mission)
    db.flush()
    db.refresh(mission)
    return mission


def update_mission(db: Session, mission: Mission, changes: dict[str, Any]) -> Mission:
    """Apply only the fields present in ``changes``; everything is validated first."""
    cleaned: dict[str, Any] = {}
    if "title" in changes:
        cleaned["title"] = validate_title(changes["title"])
    if "brief" in changes:
        cleaned["brief"] = validate_brief(changes["brief"])
    if "status" in changes:
        cleaned["status"] = validate_status(changes["status"])
    if "constraints" in changes:
        cleaned["constraints"] = validate_constraints(changes["constraints"])
    for field, value in cleaned.items():
        setattr(mission, field, value)
    db.flush()
    return mission


def delete_mission(db: Session, mission: Mission) -> None:
    db.delete(mission)
    db.flush()
