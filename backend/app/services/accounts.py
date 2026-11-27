"""Demo account sign-in.

The preview ships two fixed demo accounts (guest and Arwa). Credentials come from settings
(matching the login
page), are compared in constant time, and a successful sign-in upserts the user row and
returns a signed, expiring token. This is a stand-in for real accounts, not a substitute:
there is no registration, password storage or reset.
"""

from __future__ import annotations

import hmac
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.security import issue_token
from backend.app.db.models import User


def demo_accounts(settings: Settings) -> list[tuple[str, str, str]]:
    """The preview's fixed accounts as (email, password, display name)."""
    return [
        (settings.demo_login_email.strip().lower(), settings.demo_login_password, "Guest shopper"),
        (settings.demo_arwa_email.strip().lower(), settings.demo_arwa_password, "Arwa"),
    ]


def authenticate_demo(db: Session, settings: Settings, email: str, password: str) -> User | None:
    matched: tuple[str, str] | None = None
    # Every account is compared so the time taken does not reveal which one exists.
    for account_email, account_password, name in demo_accounts(settings):
        email_ok = hmac.compare_digest(email.strip().lower().encode(), account_email.encode())
        password_ok = hmac.compare_digest(password.encode(), account_password.encode())
        if email_ok and password_ok:
            matched = (account_email, name)
    if matched is None:
        return None
    expected_email, name = matched
    user = db.scalars(select(User).where(User.email == expected_email)).one_or_none()
    if user is None:
        user = User(id=str(uuid.uuid4()), email=expected_email, display_name=name)
        db.add(user)
        db.flush()
    return user


def token_for(user: User, settings: Settings) -> str:
    return issue_token(user.id, settings.auth_secret, ttl_seconds=settings.auth_token_ttl_seconds)


def get_user(db: Session, user_id: str) -> User | None:
    return db.get(User, user_id)
