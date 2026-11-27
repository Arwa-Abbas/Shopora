"""Shopping missions owned by the signed-in user."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.db.models import Mission, User
from backend.app.db.session import get_db
from backend.app.schemas.workspace import MissionCreate, MissionResponse, MissionUpdate
from backend.app.services import missions as service

router = APIRouter(prefix="/missions", tags=["missions"])


def _owned(db: Session, user: User, mission_id: str) -> Mission:
    mission = service.get_mission(db, user.id, mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return mission


@router.get("", response_model=list[MissionResponse])
def list_missions(
    user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]
) -> list[Mission]:
    return service.list_missions(db, user.id)


@router.post("", response_model=MissionResponse, status_code=201)
def create_mission(
    payload: MissionCreate,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Mission:
    try:
        mission = service.create_mission(db, user.id, **payload.model_dump())
    except service.MissionError as exc:
        db.rollback()
        status = 409 if exc.code == "limit" else 422
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    db.commit()
    return mission


@router.get("/{mission_id}", response_model=MissionResponse)
def read_mission(
    mission_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Mission:
    return _owned(db, user, mission_id)


@router.patch("/{mission_id}", response_model=MissionResponse)
def update_mission(
    mission_id: str,
    payload: MissionUpdate,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Mission:
    mission = _owned(db, user, mission_id)
    try:
        service.update_mission(db, mission, payload.model_dump(exclude_unset=True))
    except service.MissionError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return mission


@router.delete("/{mission_id}", status_code=204)
def delete_mission(
    mission_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    service.delete_mission(db, _owned(db, user, mission_id))
    db.commit()
    return Response(status_code=204)
