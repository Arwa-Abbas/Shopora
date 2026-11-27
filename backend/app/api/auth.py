"""Sign-in and the current-user dependencies."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.core.security import verify_token
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.schemas.workspace import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    UserResponse,
)
from backend.app.services import accounts

router = APIRouter(prefix="/auth", tags=["auth"])


def get_optional_user(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> User | None:
    """The signed-in user, or ``None`` for anonymous requests.

    A token that is present but invalid is an error, not anonymity: silently downgrading
    would let a stale client keep "working" without its saved preferences or cart.
    """
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    user_id = None
    if scheme.lower() == "bearer":
        user_id = verify_token(token.strip(), settings.auth_secret)
    user = accounts.get_user(db, user_id) if user_id else None
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session. Sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user(
    user: Annotated[User | None, Depends(get_optional_user)],
) -> User:
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Sign in to use this feature.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginResponse:
    user = accounts.authenticate(db, settings, payload.email, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    db.commit()
    return LoginResponse(
        token=accounts.token_for(user, settings),
        expires_in=settings.auth_token_ttl_seconds,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=LoginResponse, status_code=201)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginResponse:
    """Create an account and sign the new user in."""
    try:
        user = accounts.register_user(db, settings, **payload.model_dump())
    except accounts.AccountError as exc:
        status = 409 if exc.code == "email_taken" else 422
        raise HTTPException(status_code=status, detail=exc.message) from exc
    db.commit()
    return LoginResponse(
        token=accounts.token_for(user, settings),
        expires_in=settings.auth_token_ttl_seconds,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def me(user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return UserResponse.model_validate(user)
