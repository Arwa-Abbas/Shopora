from backend.app.main import app, liveness


def test_liveness() -> None:
    response = liveness()
    assert response["status"] == "ok"


def test_openapi_contains_api_health() -> None:
    assert "/api/health" in app.openapi()["paths"]
