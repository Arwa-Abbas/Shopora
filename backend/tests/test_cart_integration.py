"""End-to-end cart behaviour against a real PostgreSQL.

Skipped unless SHOPORA_TEST_DATABASE_URL points at a migrated database. Everything runs
inside one transaction that is rolled back, so it leaves no data behind, but still use a
scratch database rather than one you care about.

    set SHOPORA_TEST_DATABASE_URL=postgresql+psycopg://shopora:shopora_dev@localhost:5432/shopora
"""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.db.models import Product, User
from backend.app.services import cart as carts
from backend.app.services.cart_policy import CartActionError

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
def world(db: Session):
    user = User(id=str(uuid.uuid4()), email=f"{uuid.uuid4()}@test.local")
    other = User(id=str(uuid.uuid4()), email=f"{uuid.uuid4()}@test.local")
    shoe = Product(
        parent_asin="ITEST0001",
        title="Integration shoe",
        source="test",
        historical_price=40,
        features=[],
        categories=[],
        details={},
        updated_at=datetime.now(UTC),
    )
    free = Product(
        parent_asin="ITEST0002",
        title="Unpriced hat",
        source="test",
        features=[],
        categories=[],
        details={},
        updated_at=datetime.now(UTC),
    )
    db.add_all([user, other])
    db.flush()
    db.add_all([shoe, free])
    db.flush()
    return user.id, other.id


def test_prepare_does_not_touch_the_cart(db, world) -> None:
    user, _ = world
    carts.prepare_action(db, user, action="add", parent_asin="ITEST0001", quantity=2)
    assert carts.get_cart_view(db, user)["items"] == []


def test_confirm_applies_exactly_once_and_replays_safely(db, world) -> None:
    user, _ = world
    record, token = carts.prepare_action(
        db, user, action="add", parent_asin="ITEST0001", quantity=2
    )
    done, applied = carts.confirm_action(db, user, record.id, token)
    assert applied and done.status == "committed"
    assert carts.get_cart_view(db, user)["item_count"] == 2

    again, applied_again = carts.confirm_action(db, user, record.id, token)
    assert not applied_again and again.result == done.result
    assert carts.get_cart_view(db, user)["item_count"] == 2  # not 4


def test_wrong_token_and_wrong_user_change_nothing(db, world) -> None:
    user, other = world
    record, token = carts.prepare_action(db, user, action="add", parent_asin="ITEST0001")
    with pytest.raises(CartActionError) as bad:
        carts.confirm_action(db, user, record.id, "guess")
    assert bad.value.code == "bad_token"
    with pytest.raises(CartActionError) as stranger:
        carts.confirm_action(db, other, record.id, token)
    assert stranger.value.code == "not_found"
    assert carts.get_cart_view(db, user)["items"] == []


def test_expired_and_cancelled_actions_cannot_be_committed(db, world) -> None:
    user, _ = world
    past = datetime.now(UTC) - timedelta(hours=1)
    stale, stale_token = carts.prepare_action(
        db, user, action="add", parent_asin="ITEST0001", now=past, ttl_seconds=60
    )
    with pytest.raises(CartActionError) as expired:
        carts.confirm_action(db, user, stale.id, stale_token)
    assert expired.value.code == "expired" and stale.status == "expired"

    dropped, dropped_token = carts.prepare_action(db, user, action="add", parent_asin="ITEST0001")
    carts.cancel_action(db, user, dropped.id)
    with pytest.raises(CartActionError) as cancelled:
        carts.confirm_action(db, user, dropped.id, dropped_token)
    assert cancelled.value.code == "cancelled"
    assert carts.get_cart_view(db, user)["items"] == []


def test_totals_label_unpriced_items_and_removal_works(db, world) -> None:
    user, _ = world
    for asin, quantity in (("ITEST0001", 2), ("ITEST0002", 1)):
        record, token = carts.prepare_action(
            db, user, action="add", parent_asin=asin, quantity=quantity
        )
        carts.confirm_action(db, user, record.id, token)
    view = carts.get_cart_view(db, user)
    assert view["total_historical_price"] == 80.0 and view["unpriced_items"] == 1

    record, token = carts.prepare_action(db, user, action="remove", parent_asin="ITEST0001")
    carts.confirm_action(db, user, record.id, token)
    assert [item["parent_asin"] for item in carts.get_cart_view(db, user)["items"]] == ["ITEST0002"]


def test_unknown_product_and_removing_what_is_absent_are_refused(db, world) -> None:
    user, _ = world
    with pytest.raises(CartActionError) as unknown:
        carts.prepare_action(db, user, action="add", parent_asin="NOSUCHASIN")
    assert unknown.value.code == "product_not_found"
    with pytest.raises(CartActionError) as absent:
        carts.prepare_action(db, user, action="remove", parent_asin="ITEST0001")
    assert absent.value.code == "not_in_cart"
