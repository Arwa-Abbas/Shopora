"""HTTP behaviour of sign-in, memory and the cart approval flow.

The database is faked at the service boundary; the real routers, dependencies, token
verification and error mapping are exercised.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.core.security import issue_token
from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services import accounts
from backend.app.services import cart as cart_service
from backend.app.services import preferences as prefs
from backend.app.services.cart_policy import CartActionError

USER = SimpleNamespace(id="user-1", email="guestlocal@gmail.com", display_name="Guest shopper")


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def scalars(self, *_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(one_or_none=lambda: None)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


@pytest.fixture
def db() -> FakeSession:
    return FakeSession()


@pytest.fixture
def client(db: FakeSession, monkeypatch: pytest.MonkeyPatch):
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(accounts, "get_user", lambda _db, uid: USER if uid == USER.id else None)
    yield TestClient(app)
    app.dependency_overrides.clear()


def _auth() -> dict[str, str]:
    token = issue_token(USER.id, get_settings().auth_secret, ttl_seconds=600)
    return {"Authorization": f"Bearer {token}"}


def _action(status: str = "pending", **extra: Any) -> SimpleNamespace:
    return SimpleNamespace(
        id="act-1",
        status=status,
        preview={"action": "add", "title": "Shoe", "quantity_after": 1},
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        result={},
        **extra,
    )


def test_login_rejects_wrong_credentials(client: TestClient) -> None:
    response = client.post("/api/auth/login", json={"email": "x@y.z", "password": "nope"})
    assert response.status_code == 401


def test_login_returns_a_token_that_authenticates(client, monkeypatch) -> None:
    monkeypatch.setattr(accounts, "authenticate_demo", lambda *_: USER)
    response = client.post("/api/auth/login", json={"email": "a@b.c", "password": "p"})
    assert response.status_code == 200
    token = response.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["id"] == USER.id


@pytest.mark.parametrize("path", ["/api/cart", "/api/memory", "/api/auth/me"])
def test_protected_routes_require_a_session(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("header", ["Bearer garbage", "Basic abc", "Bearer ", "nonsense"])
def test_a_bad_token_is_an_error_not_anonymous_access(client: TestClient, header: str) -> None:
    assert client.get("/api/cart", headers={"Authorization": header}).status_code == 401


def test_an_expired_token_is_rejected(client: TestClient) -> None:
    token = issue_token(USER.id, get_settings().auth_secret, ttl_seconds=-5)
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_memory_rejects_unknown_keys_and_bad_values(client: TestClient) -> None:
    headers = _auth()
    unknown = client.put("/api/memory/credit_card", json={"value": "4111"}, headers=headers)
    assert unknown.status_code == 422
    bad = client.put("/api/memory/max_price", json={"value": "cheap"}, headers=headers)
    assert bad.status_code == 422


def test_memory_write_is_persisted(client, db, monkeypatch) -> None:
    row = SimpleNamespace(key="stores", value=["Nike"], source="user", updated_at=datetime.now(UTC))
    monkeypatch.setattr(prefs, "set_preference", lambda *_a, **_k: row)
    monkeypatch.setattr(db, "refresh", lambda _row: None, raising=False)
    response = client.put("/api/memory/stores", json={"value": ["Nike"]}, headers=_auth())
    assert response.status_code == 200 and response.json()["value"] == ["Nike"]
    assert db.commits == 1


def test_prepare_returns_the_token_once_and_changes_nothing_by_itself(
    client, db, monkeypatch
) -> None:
    monkeypatch.setattr(cart_service, "prepare_action", lambda *_a, **_k: (_action(), "tok-123"))
    response = client.post(
        "/api/cart/actions", json={"action": "add", "parent_asin": "B01"}, headers=_auth()
    )
    assert response.status_code == 201
    body = response.json()
    assert body["approval_token"] == "tok-123" and body["status"] == "pending"
    assert body["applied"] is None  # nothing was applied

    monkeypatch.setattr(cart_service, "get_action", lambda *_a: _action())
    fetched = client.get("/api/cart/actions/act-1", headers=_auth()).json()
    assert fetched["approval_token"] is None  # the token is never retrievable again


def test_there_is_no_single_call_cart_mutation() -> None:
    mutating = {
        (route.path, method)
        for route in app.routes
        if route.path.startswith("/api/cart")
        for method in getattr(route, "methods", set())
        if method not in {"GET", "HEAD"}
    }
    assert mutating == {
        ("/api/cart/actions", "POST"),
        ("/api/cart/actions/{action_id}/confirm", "POST"),
        ("/api/cart/actions/{action_id}/cancel", "POST"),
    }


@pytest.mark.parametrize(
    ("code", "status"),
    [("bad_token", 403), ("expired", 410), ("cancelled", 409), ("not_found", 404)],
)
def test_confirm_errors_map_to_http_statuses(client, db, monkeypatch, code, status) -> None:
    def refuse(*_a, **_k):
        raise CartActionError(code, "refused")

    monkeypatch.setattr(cart_service, "confirm_action", refuse)
    response = client.post("/api/cart/actions/act-1/confirm", json={"token": "t"}, headers=_auth())
    assert response.status_code == status
    # An expiry is recorded; every other refusal leaves no partial state behind.
    assert (db.commits, db.rollbacks) == ((1, 0) if code == "expired" else (0, 1))


def test_confirm_reports_whether_the_change_was_applied(client, monkeypatch) -> None:
    monkeypatch.setattr(
        cart_service, "confirm_action", lambda *_a, **_k: (_action("committed"), False)
    )
    body = client.post(
        "/api/cart/actions/act-1/confirm", json={"token": "t"}, headers=_auth()
    ).json()
    assert body["status"] == "committed" and body["applied"] is False
