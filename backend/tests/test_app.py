import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from tests.conftest import FRONTEND_ORIGIN


def test_docs_are_served(client: TestClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


def test_openapi_schema_lists_health(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()

    assert schema["info"]["title"] == "Nodebook API"
    assert "/health" in schema["paths"]


def test_cors_allows_the_frontend_with_credentials(client: TestClient) -> None:
    response = client.options(
        "/api/v1/notes",
        headers={"Origin": FRONTEND_ORIGIN, "Access-Control-Request-Method": "POST"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_rejects_other_origins(client: TestClient) -> None:
    response = client.options(
        "/api/v1/notes",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )

    assert "access-control-allow-origin" not in response.headers


def test_app_does_not_start_without_required_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "JWT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    main.get_settings.cache_clear()

    with pytest.raises(ValidationError):
        main.create_app()

    main.get_settings.cache_clear()
