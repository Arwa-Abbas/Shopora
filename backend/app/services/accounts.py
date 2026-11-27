"""Accounts: registration, sign-in and the two fixed demo accounts.

The preview ships two demo accounts (Guest and Arwa) whose credentials come from settings.
Anyone else can register with a first and last name, an email and a password. Passwords are
stored only as scrypt hashes, are compared in constant time, and a successful sign-in returns a
signed, expiring token. There is no password reset or email verification yet.
"""

from __future__ import annotations

import hmac
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.security import hash_password, issue_token, verify_password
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


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
#: Verified against when no account matches, so a wrong email costs the same time.
_DUMMY_HASH = hash_password("not-a-real-password")


class AccountError(Exception):
    """A registration refusal with a stable code and a message safe to show the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalars(select(User).where(User.email == email.strip().lower())).one_or_none()


def authenticate(db: Session, settings: Settings, email: str, password: str) -> User | None:
    """Demo accounts first, then registered accounts."""
    user = authenticate_demo(db, settings, email, password)
    if user is not None:
        return user
    candidate = find_user_by_email(db, email)
    ok = verify_password(password, candidate.password_hash if candidate else _DUMMY_HASH)
    return candidate if candidate is not None and ok else None


def register_user(
    db: Session,
    settings: Settings,
    *,
    first_name: str,
    last_name: str,
    email: str,
    password: str,
    confirm_password: str,
) -> User:
    first, last = " ".join(first_name.split()), " ".join(last_name.split())
    address = email.strip().lower()
    if not first or not last:
        raise AccountError("name_required", "Enter your first and last name.")
    if not _EMAIL.match(address) or len(address) > 320:
        raise AccountError("invalid_email", "Enter a valid email address.")
    if len(password) < 8:
        raise AccountError("weak_password", "Use a password of at least 8 characters.")
    if password != confirm_password:
        raise AccountError("password_mismatch", "The two passwords do not match.")
    reserved = {account_email for account_email, _, _ in demo_accounts(settings)}
    if address in reserved or find_user_by_email(db, address) is not None:
        raise AccountError("email_taken", "An account with that email already exists.")
    user = User(
        id=str(uuid.uuid4()),
        email=address,
        first_name=first,
        last_name=last,
        display_name=f"{first} {last}",
        password_hash=hash_password(password),
    )
    db.add(user)
    db.flush()
    return user
