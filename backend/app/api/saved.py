"""The signed-in user's saved items."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.schemas.workspace import SavedItemResponse
from backend.app.services import saved as service

router = APIRouter(prefix="/saved", tags=["saved"])

AsinPath = Annotated[str, Path(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")]


@router.get("", response_model=list[SavedItemResponse])
def list_saved(
    user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]
) -> list[dict]:
    return service.list_saved(db, user.id)


@router.put("/{parent_asin}", response_model=SavedItemResponse)
def save_item(
    parent_asin: AsinPath,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        item = service.save_item(db, user.id, parent_asin)
    except service.SavedError as exc:
        db.rollback()
        raise HTTPException(
            status_code=404 if exc.code == "product_not_found" else 409, detail=str(exc)
        ) from exc
    db.commit()
    return item


@router.delete("/{parent_asin}", status_code=204)
def unsave_item(
    parent_asin: AsinPath,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    service.unsave_item(db, user.id, parent_asin)
    db.commit()
    return Response(status_code=204)
