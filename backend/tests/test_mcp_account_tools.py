"""MCP preference and cart tools against a real PostgreSQL (rolled back afterwards).

Skipped unless SHOPORA_TEST_DATABASE_URL points at a migrated database.
"""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.core.security import issue_token
from backend.app.db.models import Product, User
from backend.mcp import server as mcp_server

URL = os.environ.get("SHOPORA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SHOPORA_TEST_DATABASE_URL is not set")


@pytest.fixture
def world():
    engine = create_engine(URL)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    user = User(id=str(uuid.uuid4()), email=f"{uuid.uuid4()}@test.local")
    other = User(id=str(uuid.uuid4()), email=f"{uuid.uuid4()}@test.local")
    shoe = Product(
        parent_asin="MCPTEST01", title="MCP shoe", source="test", historical_price=40,
        features=[], categories=[], details={}, updated_at=datetime.now(UTC),
    )  # fmt: skip
    session.add_all([user, other])
    session.flush()
    session.add(shoe)
    session.flush()

    @contextmanager
    def factory():
        yield session  # one transaction, rolled back at teardown; commit() only flushes

    yield factory, user.id, other.id
    session.close()
    transaction.rollback()
    connection.close()
    engine.dispose()


def _call(factory, user_id: str | None, name: str, arguments: dict | None = None):
    server = mcp_server.create_server(factory, identity=lambda: user_id)

    async def go():
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            return await client.call_tool(name, arguments or {})

    return anyio.run(go)


def _data(result) -> dict:
    assert not result.isError, result.content
    data = result.structuredContent
    return data.get("result", data)


def test_preferences_round_trip_and_lists_merge(world) -> None:
    factory, user, _ = world
    _data(_call(factory, user, "set_user_preference", {"key": "sizes", "value": ["M"]}))
    _data(_call(factory, user, "set_user_preference", {"key": "sizes", "value": ["L"]}))
    prefs = _data(_call(factory, user, "get_user_preferences"))["preferences"]
    assert prefs["sizes"] == ["M", "L"]


def test_unknown_preference_key_is_rejected(world) -> None:
    factory, user, _ = world
    assert _call(factory, user, "set_user_preference", {"key": "password", "value": "x"}).isError


def test_prepare_leaves_the_cart_unchanged_until_commit(world) -> None:
    factory, user, _ = world
    prepared = _data(
        _call(factory, user, "prepare_cart_action",
              {"action": "add", "parent_asin": "MCPTEST01", "quantity": 2})
    )  # fmt: skip
    assert prepared["status"] == "awaiting_confirmation"
    assert _data(_call(factory, user, "view_cart"))["items"] == []

    committed = _data(
        _call(factory, user, "commit_cart_action",
              {"action_id": prepared["action_id"], "approval_token": prepared["approval_token"]})
    )  # fmt: skip
    assert committed["applied"] is True
    items = _data(_call(factory, user, "view_cart"))["items"]
    assert [(i["parent_asin"], i["quantity"]) for i in items] == [("MCPTEST01", 2)]


def test_commit_replay_does_not_apply_twice_and_wrong_token_is_refused(world) -> None:
    factory, user, _ = world
    prepared = _data(
        _call(factory, user, "prepare_cart_action", {"action": "add", "parent_asin": "MCPTEST01"})
    )
    args = {"action_id": prepared["action_id"], "approval_token": prepared["approval_token"]}
    assert _call(factory, user, "commit_cart_action", {**args, "approval_token": "wrong"}).isError
    assert _data(_call(factory, user, "commit_cart_action", args))["applied"] is True
    assert _data(_call(factory, user, "commit_cart_action", args))["applied"] is False
    items = _data(_call(factory, user, "view_cart"))["items"]
    assert items[0]["quantity"] == 1


def test_another_user_cannot_commit_or_cancel_the_action(world) -> None:
    factory, user, other = world
    prepared = _data(
        _call(factory, user, "prepare_cart_action", {"action": "add", "parent_asin": "MCPTEST01"})
    )
    args = {"action_id": prepared["action_id"], "approval_token": prepared["approval_token"]}
    assert _call(factory, other, "commit_cart_action", args).isError
    assert _call(factory, other, "cancel_cart_action", {"action_id": prepared["action_id"]}).isError


def test_cancelled_action_can_never_be_committed(world) -> None:
    factory, user, _ = world
    prepared = _data(
        _call(factory, user, "prepare_cart_action", {"action": "add", "parent_asin": "MCPTEST01"})
    )
    _data(_call(factory, user, "cancel_cart_action", {"action_id": prepared["action_id"]}))
    args = {"action_id": prepared["action_id"], "approval_token": prepared["approval_token"]}
    assert _call(factory, user, "commit_cart_action", args).isError


def test_token_identity_verifies_signature_and_expiry(monkeypatch) -> None:
    from backend.app.core.config import get_settings

    secret = get_settings().auth_secret
    good = issue_token("user-1", secret, ttl_seconds=60)
    expired = issue_token("user-1", secret, ttl_seconds=-5)
    assert mcp_server.token_identity(good)() == "user-1"
    assert mcp_server.token_identity(expired)() is None
    assert mcp_server.token_identity(good + "x")() is None
    assert mcp_server.token_identity("")() is None
