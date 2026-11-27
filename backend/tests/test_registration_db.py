"""Register and sign in through the real API and a migrated PostgreSQL (rolled back afterwards).

Skipped unless SHOPORA_TEST_DATABASE_URL points at a migrated database.
"""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.main import app

URL = os.environ.get("SHOPORA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SHOPORA_TEST_DATABASE_URL is not set")


@pytest.fixture
def client():
    connection = create_engine(URL).connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()
    session.close()
    transaction.rollback()
    connection.close()


def _details(email: str, **extra: str) -> dict[str, str]:
    return {
        "first_name": "Sara",
        "last_name": "Khan",
        "email": email,
        "password": "correct horse",
        "confirm_password": "correct horse",
        **extra,
    }


def test_register_then_sign_in(client: TestClient) -> None:
    email = f"{uuid.uuid4()}@test.local"
    created = client.post("/api/auth/register", json=_details(email))
    assert created.status_code == 201
    user = created.json()["user"]
    assert user["display_name"] == "Sara Khan" and user["first_name"] == "Sara"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {created.json()['token']}"})
    assert me.status_code == 200 and me.json()["email"] == email

    ok = client.post("/api/auth/login", json={"email": email.upper(), "password": "correct horse"})
    assert ok.status_code == 200 and ok.json()["user"]["id"] == user["id"]
    bad = client.post("/api/auth/login", json={"email": email, "password": "wrong password"})
    assert bad.status_code == 401


def test_duplicate_and_mismatch_are_refused(client: TestClient) -> None:
    email = f"{uuid.uuid4()}@test.local"
    assert client.post("/api/auth/register", json=_details(email)).status_code == 201
    assert client.post("/api/auth/register", json=_details(email)).status_code == 409
    mismatch = _details(f"{uuid.uuid4()}@test.local", confirm_password="different one")
    assert client.post("/api/auth/register", json=mismatch).status_code == 422
