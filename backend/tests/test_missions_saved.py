"""Missions and saved items: validation and HTTP behaviour (service boundary faked)."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.core.security import issue_token
from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services import accounts
from backend.app.services import missions as missions_service
from backend.app.services import saved as saved_service
from backend.app.services.missions import MissionError, validate_constraints

USER = SimpleNamespace(id="user-1", email="a@b.c", display_name="A")


def _mission(**overrides):
    base = {
        "id": "m-1",
        "title": "Autumn running kit",
        "brief": None,
        "status": "draft",
        "constraints": {"max_price": 60.0},
        "created_at": datetime(2026, 11, 27, tzinfo=UTC),
        "user_id": USER.id,
    }
    return SimpleNamespace(**{**base, **overrides})


class FakeDb:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


@pytest.fixture
def db():
    return FakeDb()


@pytest.fixture
def client(db, monkeypatch):
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(accounts, "get_user", lambda _db, uid: USER if uid == USER.id else None)
    yield TestClient(app)
    app.dependency_overrides.clear()


def _auth():
    token = issue_token(USER.id, get_settings().auth_secret, ttl_seconds=600)
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------------- validation


def test_constraints_reuse_preference_rules_and_add_min_price() -> None:
    cleaned = validate_constraints(
        {"max_price": 80, "min_price": 20, "stores": [" Nike ", "nike"], "min_rating": 4}
    )
    assert cleaned == {"max_price": 80.0, "min_price": 20.0, "stores": ["Nike"], "min_rating": 4.0}


@pytest.mark.parametrize(
    "raw",
    [
        [],
        "cheap",
        {"password": "x"},
        {"max_price": "50"},
        {"min_price": -1},
        {"min_price": 90, "max_price": 10},
        {"stores": "Nike"},
        {"min_rating": 9},
    ],
)
def test_bad_constraints_are_refused(raw) -> None:
    with pytest.raises(MissionError):
        validate_constraints(raw)


@pytest.mark.parametrize("title", ["", "   ", None, "x" * 201])
def test_bad_titles_are_refused(title) -> None:
    with pytest.raises(MissionError):
        missions_service.validate_title(title)


def test_status_must_be_known() -> None:
    assert missions_service.validate_status("active") == "active"
    with pytest.raises(MissionError):
        missions_service.validate_status("archived")


# ------------------------------------------------------------------------------- HTTP


@pytest.mark.parametrize("path", ["/api/missions", "/api/saved"])
def test_both_resources_require_sign_in(client, path) -> None:
    assert client.get(path).status_code == 401


def test_create_mission_commits_and_returns_it(client, db, monkeypatch) -> None:
    monkeypatch.setattr(missions_service, "create_mission", lambda *_a, **_k: _mission())
    response = client.post(
        "/api/missions",
        json={"title": "Autumn running kit", "constraints": {"max_price": 60}},
        headers=_auth(),
    )
    assert response.status_code == 201 and response.json()["title"] == "Autumn running kit"
    assert db.commits == 1


def test_a_mission_rule_violation_is_a_422_and_rolls_back(client, db, monkeypatch) -> None:
    def refuse(*_a, **_k):
        raise MissionError("Unknown constraint 'x'")

    monkeypatch.setattr(missions_service, "create_mission", refuse)
    response = client.post("/api/missions", json={"title": "t"}, headers=_auth())
    assert response.status_code == 422 and (db.commits, db.rollbacks) == (0, 1)


def test_the_mission_limit_is_a_409(client, monkeypatch) -> None:
    def refuse(*_a, **_k):
        raise MissionError("too many", "limit")

    monkeypatch.setattr(missions_service, "create_mission", refuse)
    assert client.post("/api/missions", json={"title": "t"}, headers=_auth()).status_code == 409


def test_someone_elses_mission_is_a_404_for_every_verb(client, monkeypatch) -> None:
    monkeypatch.setattr(missions_service, "get_mission", lambda *_a: None)
    headers = _auth()
    assert client.get("/api/missions/m-9", headers=headers).status_code == 404
    assert (
        client.patch("/api/missions/m-9", json={"title": "x"}, headers=headers).status_code == 404
    )
    assert client.delete("/api/missions/m-9", headers=headers).status_code == 404


def test_patch_sends_only_the_fields_the_client_sent(client, monkeypatch) -> None:
    seen = {}
    mission = _mission()
    monkeypatch.setattr(missions_service, "get_mission", lambda *_a: mission)

    def update(_db, _mission, changes):
        seen.update(changes)
        mission.status = changes.get("status", mission.status)
        return mission

    monkeypatch.setattr(missions_service, "update_mission", update)
    response = client.patch("/api/missions/m-1", json={"status": "active"}, headers=_auth())
    assert response.status_code == 200 and seen == {"status": "active"}


def test_an_unknown_status_is_rejected_by_the_schema(client) -> None:
    response = client.post(
        "/api/missions", json={"title": "t", "status": "archived"}, headers=_auth()
    )
    assert response.status_code == 422


def test_saving_is_idempotent_and_validates_the_id(client, db, monkeypatch) -> None:
    item = {
        "parent_asin": "B01", "title": "Shoe", "store": None, "main_category": None,
        "historical_price": 10.0, "price_unknown": False, "average_rating": 4.0,
        "rating_number": 3, "image_url": None, "saved_at": datetime.now(UTC),
    }  # fmt: skip
    monkeypatch.setattr(saved_service, "save_item", lambda *_a: item)
    headers = _auth()
    assert client.put("/api/saved/B01", headers=headers).status_code == 200
    assert client.put("/api/saved/B01", headers=headers).status_code == 200
    assert client.put("/api/saved/B01%3B%20DROP", headers=headers).status_code == 422
    assert client.put(f"/api/saved/{'B' * 21}", headers=headers).status_code == 422


def test_saving_an_unknown_product_is_a_404(client, monkeypatch) -> None:
    def refuse(*_a):
        raise saved_service.SavedError("not in catalog", "product_not_found")

    monkeypatch.setattr(saved_service, "save_item", refuse)
    assert client.put("/api/saved/NOPE", headers=_auth()).status_code == 404


def test_unsaving_is_idempotent(client, db, monkeypatch) -> None:
    monkeypatch.setattr(saved_service, "unsave_item", lambda *_a: None)
    assert client.delete("/api/saved/B01", headers=_auth()).status_code == 204
    assert client.delete("/api/saved/B01", headers=_auth()).status_code == 204
