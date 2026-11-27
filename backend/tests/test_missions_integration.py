"""Missions and saved items against a real PostgreSQL (skipped without a database).

Runs in one rolled-back transaction. See test_cart_integration.py for how to enable it.
"""

import os
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.db.models import Product, User
from backend.app.services import missions, saved

URL = os.environ.get("SHOPORA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SHOPORA_TEST_DATABASE_URL is not set")


@pytest.fixture
def db():
    engine = create_engine(URL)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, autoflush=False, expire_on_commit=False)
    yield session
    session.close()
    transaction.rollback()
    connection.close()
    engine.dispose()


@pytest.fixture
def world(db):
    users = [User(id=str(uuid.uuid4()), email=f"{uuid.uuid4()}@t.local") for _ in range(2)]
    db.add_all(users)
    db.flush()
    db.add(
        Product(
            parent_asin="MTEST0001",
            title="Saved shoe",
            source="test",
            historical_price=25,
            features=[],
            categories=[],
            details={},
            updated_at=datetime.now(UTC),
        )
    )
    db.flush()
    return users[0].id, users[1].id


def test_mission_lifecycle_and_ownership(db, world) -> None:
    owner, other = world
    mission = missions.create_mission(
        db, owner, title="  Winter coat  ", constraints={"max_price": 120, "stores": ["A"]}
    )
    assert mission.title == "Winter coat" and mission.status == "draft"
    assert mission.constraints == {"max_price": 120.0, "stores": ["A"]}

    assert missions.get_mission(db, other, mission.id) is None  # not theirs
    assert missions.get_mission(db, owner, mission.id) is mission

    missions.update_mission(db, mission, {"status": "active"})
    assert mission.status == "active" and mission.title == "Winter coat"  # untouched field kept
    with pytest.raises(missions.MissionError):
        missions.update_mission(db, mission, {"title": "ok", "constraints": {"bogus": 1}})
    assert mission.title == "Winter coat"  # a refused update changes nothing

    assert [m.id for m in missions.list_missions(db, owner)] == [mission.id]
    assert missions.list_missions(db, other) == []
    missions.delete_mission(db, mission)
    assert missions.list_missions(db, owner) == []


def test_mission_limit(db, world, monkeypatch) -> None:
    owner, _ = world
    monkeypatch.setattr(missions, "MAX_MISSIONS", 2)
    missions.create_mission(db, owner, title="one")
    missions.create_mission(db, owner, title="two")
    with pytest.raises(missions.MissionError) as error:
        missions.create_mission(db, owner, title="three")
    assert error.value.code == "limit"


def test_saving_is_idempotent_scoped_and_validated(db, world) -> None:
    owner, other = world
    first = saved.save_item(db, owner, "MTEST0001")
    again = saved.save_item(db, owner, "MTEST0001")
    assert first["saved_at"] == again["saved_at"]
    assert [i["parent_asin"] for i in saved.list_saved(db, owner)] == ["MTEST0001"]
    assert saved.list_saved(db, other) == []

    with pytest.raises(saved.SavedError) as error:
        saved.save_item(db, owner, "NOSUCHASIN")
    assert error.value.code == "product_not_found"

    saved.unsave_item(db, owner, "MTEST0001")
    saved.unsave_item(db, owner, "MTEST0001")  # second removal is not an error
    assert saved.list_saved(db, owner) == []
