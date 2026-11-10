"""HTTP contract for the chat endpoints.

Exercises the real FastAPI route, request validation, and response schema with
the database and the provider stubbed out, so the shape the frontend consumes
is verified without needing PostgreSQL or an API key.
"""

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentic.tools.registry import AgentDeps
from backend.app.api import chat as chat_api
from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services import chat as chat_service

CANDIDATE = {
    "parent_asin": "B01",
    "title": "Breathable running shoe",
    "store": "Example Brand",
    "main_category": "Shoes",
    "historical_price": 39.99,
    "average_rating": 4.4,
    "rating_number": 210,
    "image_url": None,
    "source": "test",
    "score": 1.0,
    "price_unknown": False,
    "match_reasons": ["historical price 39.99 is within budget"],
}


class FakeSession:
    """Stands in for a SQLAlchemy session; the endpoint only writes through the service."""

    def add(self, _obj: Any) -> None: ...
    def flush(self) -> None: ...
    def commit(self) -> None: ...


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    stored: list[dict[str, Any]] = []

    def fake_ensure_session(_db, session_id, *, first_message, user_id=None):
        return SimpleNamespace(id=session_id or "session-1", user_id=user_id)

    def fake_add_message(_db, **kwargs):
        stored.append(kwargs)
        return SimpleNamespace(**kwargs)

    def fake_build_deps(_db, *, provider=None, max_results=8):
        def search(query: str, constraints: dict[str, Any], limit: int):
            return [dict(CANDIDATE)], 1

        return AgentDeps(search_catalog=search, provider=None, max_results=max_results)

    monkeypatch.setattr(chat_service, "ensure_session", fake_ensure_session)
    monkeypatch.setattr(chat_service, "add_message", fake_add_message)
    monkeypatch.setattr(
        chat_service,
        "conversation_context",
        lambda _db, session_id: [
            {"role": entry["role"], "content": entry["content"], "route": entry.get("route")}
            for entry in stored
            if entry["session_id"] == session_id
        ][-12:],
    )
    monkeypatch.setattr(chat_api, "build_deps", fake_build_deps)
    # No provider configured: the deterministic path runs, so no network is touched.
    monkeypatch.setattr(chat_api, "get_provider", lambda: None)

    app.dependency_overrides[get_db] = lambda: FakeSession()
    with TestClient(app) as test_client:
        test_client.stored = stored  # type: ignore[attr-defined]
        yield test_client
    app.dependency_overrides.clear()


def test_search_turn_returns_reply_candidates_and_trace(client) -> None:
    response = client.post("/api/chat", json={"message": "running shoes under $40"})

    assert response.status_code == 200
    body = response.json()
    assert body["route"] == "search"
    assert body["reply"]
    assert body["run_id"] and body["session_id"]
    assert [c["parent_asin"] for c in body["candidates"]] == ["B01"]
    assert body["candidate_total"] == 1

    # The trace the UI renders must be complete and self-consistent.
    types = [event["event_type"] for event in body["trace"]]
    assert types[0] == "run_started" and types[-1] == "run_completed"
    assert "router_decision" in types and "tool_succeeded" in types
    assert {event["run_id"] for event in body["trace"]} == {body["run_id"]}


def test_both_turns_are_persisted(client) -> None:
    client.post("/api/chat", json={"message": "running shoes"})
    roles = [entry["role"] for entry in client.stored]
    assert roles == ["user", "assistant"]
    assert client.stored[1]["route"] == "search"
    assert client.stored[1]["candidates"]


def test_cart_turn_routes_without_candidates(client) -> None:
    body = client.post("/api/chat", json={"message": "add it to my cart"}).json()
    assert body["route"] == "cart"
    assert body["candidates"] == []


def test_session_id_is_reused_for_a_follow_up(client) -> None:
    first = client.post("/api/chat", json={"message": "running shoes"}).json()
    second = client.post(
        "/api/chat", json={"message": "cheaper ones", "session_id": first["session_id"]}
    ).json()
    assert second["session_id"] == first["session_id"]
    assert second["run_id"] != first["run_id"]
    assert second["route"] == "search"
    assert second["candidates"][0]["parent_asin"] == "B01"


def test_history_returns_the_saved_trace(client, monkeypatch) -> None:
    from datetime import UTC, datetime

    reply = client.post("/api/chat", json={"message": "running shoes"}).json()
    monkeypatch.setattr(
        chat_service, "get_session", lambda _db, _id: SimpleNamespace(id=reply["session_id"])
    )
    monkeypatch.setattr(
        chat_service,
        "list_messages",
        lambda _db, _id: [
            SimpleNamespace(
                id="message-1",
                role="assistant",
                content=reply["reply"],
                run_id=reply["run_id"],
                route=reply["route"],
                candidates=reply["candidates"],
                trace=reply["trace"],
                created_at=datetime.now(UTC),
            )
        ],
    )

    history = client.get(f"/api/chat/{reply['session_id']}").json()
    assert history["messages"][0]["trace"] == reply["trace"]


@pytest.mark.parametrize("payload", [{"message": ""}, {"message": "   "}, {}])
def test_blank_messages_are_rejected(client, payload) -> None:
    assert client.post("/api/chat", json=payload).status_code == 422
