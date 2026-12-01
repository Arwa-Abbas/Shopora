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

    def fake_build_deps(_db, *, provider=None, max_results=8, **_unused):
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


def test_named_product_zero_results_returned_by_chat(client, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_build_deps(_db, *, provider=None, max_results=8, **_unused):
        return AgentDeps(
            search_catalog=lambda *_: ([], 0),
            provider=None,
            max_results=max_results,
            search_web=lambda _query, _limit: [],
        )

    monkeypatch.setattr(chat_api, "build_deps", fake_build_deps)
    response = client.post("/api/chat", json={"message": "show me sneakers zorbonix"})

    assert response.status_code == 200
    body = response.json()
    assert body["route"] == "search"
    assert body["candidates"] == []
    assert body["choices"] == []
    assert "zorbonix" in body["reply"].lower()
    assert "couldn't find" in body["reply"].lower()
    assert "search the web" in body["reply"].lower()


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


# -- Phase 6: the recommend route over HTTP ---------------------------------

RANKED_PAIR = [
    {
        **CANDIDATE,
        "parent_asin": "P1",
        "title": "Well reviewed runner",
        "historical_price": 45.0,
        "average_rating": 4.0,
        "rating_number": 1500,
    },
    {
        **CANDIDATE,
        "parent_asin": "P2",
        "title": "Thinly reviewed runner",
        "historical_price": 45.0,
        "average_rating": 4.0,
        "rating_number": 4,
    },
]

REVIEW_ROWS = {
    "P1": (
        [
            {
                "id": "p1r1",
                "rating": 4.0,
                "title": "",
                "body": "Great quality, true to size and very comfortable",
                "helpful_vote": 40,
                "verified_purchase": True,
                "review_timestamp": None,
            }
        ],
        1500,
    ),
    "P2": (
        [
            {
                "id": "p2r1",
                "rating": 4.0,
                "title": "",
                "body": "Cheaply made, runs small and the seams frayed",
                "helpful_vote": 0,
                "verified_purchase": False,
                "review_timestamp": None,
            }
        ],
        4,
    ),
}


@pytest.fixture
def recommend_client(client, monkeypatch: pytest.MonkeyPatch):
    """The same client, but with a catalog of two equally rated products and
    review rows, so the recommend route can actually rank."""

    def fake_build_deps(_db, *, provider=None, max_results=8, **_unused):
        return AgentDeps(
            search_catalog=lambda *_: ([dict(row) for row in RANKED_PAIR], 2),
            get_reviews=lambda asin, limit: REVIEW_ROWS.get(asin, ([], 0)),
            provider=None,
            max_results=max_results,
        )

    monkeypatch.setattr(chat_api, "build_deps", fake_build_deps)
    return client


def test_recommend_turn_returns_ranked_candidates_with_score_components(
    recommend_client,
) -> None:
    response = recommend_client.post(
        "/api/chat", json={"message": "which running shoes should i buy"}
    )
    assert response.status_code == 200
    body = response.json()

    assert body["route"] == "recommend"
    # The better-reviewed product leads, and the client is given ranked order.
    assert [item["parent_asin"] for item in body["candidates"]] == ["P1", "P2"]
    top = body["candidates"][0]
    assert set(top["score_components"]) == {
        "relevance",
        "review_quality",
        "affordability",
        "preference_match",
    }
    assert top["evidence_refs"] == ["p1r1"]


def test_recommend_turn_exposes_the_ranking_budget_and_reviews(recommend_client) -> None:
    body = recommend_client.post(
        "/api/chat", json={"message": "which running shoes should i buy under $60"}
    ).json()

    recommendation = body["recommendation"]
    assert recommendation["sort_method"] == "weighted_deterministic_v1"
    assert abs(sum(recommendation["weights"].values()) - 1.0) < 1e-9
    assert "historical" in recommendation["data_freshness"]
    assert recommendation["explanation"]

    assert body["budget"]["max_price"] == 60.0
    assert body["budget"]["eligible_count"] == 2
    assert body["reviews"]["P1"]["quality_score"] > body["reviews"]["P2"]["quality_score"]


def test_recommend_turn_reports_what_a_hard_constraint_excluded(recommend_client) -> None:
    body = recommend_client.post(
        "/api/chat", json={"message": "recommend running shoes under $10"}
    ).json()

    assert body["candidates"] == []
    excluded = body["recommendation"]["excluded"]
    assert {entry["reason"] for entry in excluded} == {"over_budget"}
    assert all(entry["detail"] for entry in excluded)


def test_search_turn_carries_no_recommendation_payload(recommend_client) -> None:
    """The cheap route must not pay for, or pretend to have, a ranking."""
    body = recommend_client.post("/api/chat", json={"message": "show me running shoes"}).json()
    assert body["route"] == "search"
    assert body["recommendation"] is None
    assert body["budget"] == {}
    assert body["reviews"] == {}


def test_recommendation_payload_is_persisted_for_replay(recommend_client) -> None:
    recommend_client.post("/api/chat", json={"message": "which running shoes should i buy"})
    assistant_turns = [entry for entry in recommend_client.stored if entry["role"] == "assistant"]
    saved = assistant_turns[-1]["recommendations"]
    assert saved["recommendation"]["explanation"]
    assert saved["budget"]
    assert saved["reviews"]["P1"]["quality_score"] > 0
