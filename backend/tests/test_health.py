from backend.app.main import app, liveness


def test_liveness() -> None:
    response = liveness()
    assert response["status"] == "ok"


def test_openapi_contains_api_health() -> None:
    assert "/api/health" in app.openapi()["paths"]
    assert "/api/catalog/products" in app.openapi()["paths"]
    assert "/api/catalog/products/{parent_asin}" in app.openapi()["paths"]
    assert "/api/catalog/products/{parent_asin}/reviews" in app.openapi()["paths"]
    assert "/api/catalog/filters" in app.openapi()["paths"]
