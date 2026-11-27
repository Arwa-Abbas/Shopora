"""Registration rules and password hashing (no database: the session is a small fake)."""

from types import SimpleNamespace
from typing import Any

import pytest

from backend.app.core.config import get_settings
from backend.app.core.security import hash_password, verify_password
from backend.app.services import accounts


class FakeDb:
    def __init__(self, existing: Any = None) -> None:
        self.existing = existing
        self.added: list[Any] = []

    def scalars(self, *_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(one_or_none=lambda: self.existing)

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        pass


GOOD = {
    "first_name": " Sara ",
    "last_name": "Khan",
    "email": "Sara@Example.com ",
    "password": "correct horse",
    "confirm_password": "correct horse",
}


def test_hash_round_trip_and_salting() -> None:
    first, second = hash_password("secret-pass"), hash_password("secret-pass")
    assert first != second and "secret-pass" not in first
    assert verify_password("secret-pass", first)
    assert not verify_password("other-pass", first)
    assert not verify_password("secret-pass", None)
    assert not verify_password("secret-pass", "garbage")


def test_register_normalises_and_hashes() -> None:
    db = FakeDb()
    user = accounts.register_user(db, get_settings(), **GOOD)
    assert user.email == "sara@example.com"
    assert (user.first_name, user.last_name, user.display_name) == ("Sara", "Khan", "Sara Khan")
    assert user.password_hash != GOOD["password"] and verify_password(
        GOOD["password"], user.password_hash
    )
    assert db.added == [user]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"first_name": "  "}, "name_required"),
        ({"email": "not-an-email"}, "invalid_email"),
        ({"password": "short", "confirm_password": "short"}, "weak_password"),
        ({"confirm_password": "different one"}, "password_mismatch"),
    ],
)
def test_register_rejects_bad_input(change: dict[str, str], code: str) -> None:
    with pytest.raises(accounts.AccountError) as err:
        accounts.register_user(FakeDb(), get_settings(), **{**GOOD, **change})
    assert err.value.code == code


def test_register_rejects_taken_and_demo_emails() -> None:
    with pytest.raises(accounts.AccountError) as err:
        accounts.register_user(FakeDb(existing=object()), get_settings(), **GOOD)
    assert err.value.code == "email_taken"
    demo_email = accounts.demo_accounts(get_settings())[0][0]
    with pytest.raises(accounts.AccountError) as err:
        accounts.register_user(FakeDb(), get_settings(), **{**GOOD, "email": demo_email})
    assert err.value.code == "email_taken"


def test_authenticate_registered_user() -> None:
    stored = SimpleNamespace(password_hash=hash_password("correct horse"))
    settings = get_settings()
    assert (
        accounts.authenticate(FakeDb(stored), settings, "sara@example.com", "correct horse")
        is stored
    )
    assert accounts.authenticate(FakeDb(stored), settings, "sara@example.com", "wrong") is None
    assert accounts.authenticate(FakeDb(), settings, "nobody@example.com", "whatever1") is None
