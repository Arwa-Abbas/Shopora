"""The signed-in user's explicit preferences."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.schemas.workspace import MemoryResponse, PreferenceItem, PreferenceValue
from backend.app.services import preferences as prefs

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("", response_model=MemoryResponse)
def read_memory(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MemoryResponse:
    rows = prefs.list_preference_rows(db, user.id)
    return MemoryResponse(
        allowed_keys=list(prefs.PREFERENCE_KEYS),
        items=[PreferenceItem.model_validate(row) for row in rows],
    )


@router.put("/{key}", response_model=PreferenceItem)
def write_preference(
    key: str,
    payload: PreferenceValue,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PreferenceItem:
    try:
        row = prefs.set_preference(db, user.id, key, payload.value, source="user")
    except prefs.PreferenceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    db.refresh(row)
    return PreferenceItem.model_validate(row)


@router.delete("/{key}", status_code=204)
def remove_preference(
    key: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if not prefs.delete_preference(db, user.id, key):
        raise HTTPException(status_code=404, detail="Preference not found")
    db.commit()
    return Response(status_code=204)


@router.delete("", status_code=204)
def forget_everything(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    prefs.clear_preferences(db, user.id)
    db.commit()
    return Response(status_code=204)
