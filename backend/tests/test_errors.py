"""Every error uses the shared format from docs/api/openapi.yaml."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.errors import ApiError
from tests.conftest import FRONTEND_ORIGIN


class Body(BaseModel):
    email: str
    password: str = Field(min_length=8)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """The app, plus a few routes that fail in each way."""

    @app.get("/test/crash")
    def crash() -> None:
        raise RuntimeError("secret internal detail")

    @app.get("/test/conflict")
    def conflict() -> None:
        raise ApiError(409, "conflict", "This suggestion has already been accepted.")

    @app.get("/test/rate-limited")
    def rate_limited() -> None:
        raise ApiError(429, "rate_limited", "Too many attempts.", headers={"Retry-After": "30"})

    @app.get("/test/teapot")
    def teapot() -> None:
        raise HTTPException(418)

    @app.post("/test/body")
    def body(_: Body) -> None:
        pass

    with TestClient(app) as test_client:
        yield test_client


def test_unknown_path_is_not_found(client: TestClient) -> None:
    response = client.get("/api/v1/nope")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not found."}}


def test_wrong_method_is_method_not_allowed(client: TestClient) -> None:
    response = client.delete("/health")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert "allow" in response.headers


def test_api_error_uses_its_code_and_message(client: TestClient) -> None:
    response = client.get("/test/conflict")

    assert response.status_code == 409
    assert response.json() == {
        "error": {"code": "conflict", "message": "This suggestion has already been accepted."}
    }


def test_invalid_body_lists_each_field_without_echoing_input(client: TestClient) -> None:
    response = client.post("/test/body", json={"password": "short"})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["message"] == "The request is invalid."
    assert {detail["field"] for detail in error["details"]} == {"body.email", "body.password"}
    assert "short" not in response.text


def test_malformed_json_is_a_validation_error(client: TestClient) -> None:
    response = client.post(
        "/test/body", content="{not json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unmapped_client_error_still_uses_the_shared_format(client: TestClient) -> None:
    response = client.get("/test/teapot")

    assert response.status_code == 418
    assert response.json()["error"]["code"] == "validation_error"


def test_unexpected_error_is_internal_error_without_details(client: TestClient) -> None:
    response = client.get("/test/crash")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Something went wrong. Please try again."}
    }
    assert "secret" not in response.text


def test_unexpected_error_is_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    client.get("/test/crash")

    assert "Unhandled error on GET /test/crash" in caplog.text
    assert "RuntimeError" in caplog.text


def test_internal_error_has_cors_headers(client: TestClient) -> None:
    # Otherwise the browser hides the 500 from the client.
    response = client.get("/test/crash", headers={"Origin": FRONTEND_ORIGIN})

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"


def test_client_can_read_retry_after(client: TestClient) -> None:
    response = client.get("/test/rate-limited", headers={"Origin": FRONTEND_ORIGIN})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "30"
    assert "retry-after" in response.headers["access-control-expose-headers"].lower()
