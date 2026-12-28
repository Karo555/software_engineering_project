"""The current-user dependency, `GET /api/v1/auth/me`, and that every route requires it (#21)."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import models

ME = "/api/v1/auth/me"

# The only routes under /api/v1 that work without an access token.
PUBLIC_ROUTES = {
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
}


def make_token(
    settings: Settings,
    sub: object,
    *,
    expires_in: timedelta = timedelta(minutes=15),
    secret: str | None = None,
    algorithm: str = "HS256",
    drop: str | None = None,
) -> str:
    now = datetime.now(UTC)
    claims = {"sub": str(sub), "iat": now, "exp": now + expires_in}
    if drop:
        del claims[drop]
    key = secret if secret is not None else settings.jwt_secret.get_secret_value()
    return jwt.encode(claims, key, algorithm=algorithm)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def assert_unauthorized(response) -> None:
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"


# ---------------------------------------------- every route requires a user


def api_operations(app: FastAPI) -> set[tuple[str, str]]:
    """Every (method, path) under /api/v1, from the app's own OpenAPI schema."""
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/api/v1")
        for method in operations
    }


def test_every_non_public_route_rejects_requests_without_a_token(
    app: FastAPI, client: TestClient
) -> None:
    protected = api_operations(app) - PUBLIC_ROUTES
    assert protected  # otherwise this test would check nothing

    for method, path in sorted(protected):
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)  # fill in path parameters
        response = client.request(method, url, json={})
        assert response.status_code == 401, (
            f"{method} {path} works without a token: add `user: CurrentUser` to it, "
            "or list it in PUBLIC_ROUTES"
        )


def test_protected_routes_show_the_bearer_requirement_in_the_docs(app: FastAPI) -> None:
    # So the "Authorize" button in /docs applies to them.
    paths = app.openapi()["paths"]
    for method, path in api_operations(app) - PUBLIC_ROUTES:
        assert paths[path][method.lower()].get("security") == [{"HTTPBearer": []}], path


def test_public_routes_all_exist(app: FastAPI) -> None:
    # Keeps PUBLIC_ROUTES from listing a route that was renamed or removed.
    assert api_operations(app) >= PUBLIC_ROUTES


# --------------------------------------------- invalid tokens (no database)


def test_missing_token_returns_401(client: TestClient) -> None:
    assert_unauthorized(client.get(ME))


@pytest.mark.parametrize("header", ["Basic dXNlcjpwYXNz", "Bearer", "Bearer not-a-jwt", "token"])
def test_malformed_authorization_header_returns_401(client: TestClient, header: str) -> None:
    assert_unauthorized(client.get(ME, headers={"Authorization": header}))


def test_expired_token_returns_401(client: TestClient, settings: Settings) -> None:
    token = make_token(settings, uuid.uuid4(), expires_in=timedelta(seconds=-1))
    assert_unauthorized(client.get(ME, headers=bearer(token)))


def test_token_signed_with_another_key_returns_401(client: TestClient, settings: Settings) -> None:
    token = make_token(settings, uuid.uuid4(), secret="y" * 32)
    assert_unauthorized(client.get(ME, headers=bearer(token)))


def test_unsigned_token_returns_401(client: TestClient, settings: Settings) -> None:
    # "alg": "none" must never be accepted.
    token = jwt.encode({"sub": str(uuid.uuid4()), "exp": 9999999999, "iat": 0}, None, "none")
    assert_unauthorized(client.get(ME, headers=bearer(token)))


@pytest.mark.parametrize("claim", ["sub", "exp", "iat"])
def test_token_missing_a_claim_returns_401(
    client: TestClient, settings: Settings, claim: str
) -> None:
    token = make_token(settings, uuid.uuid4(), drop=claim)
    assert_unauthorized(client.get(ME, headers=bearer(token)))


def test_token_whose_subject_is_not_a_user_id_returns_401(
    client: TestClient, settings: Settings
) -> None:
    assert_unauthorized(client.get(ME, headers=bearer(make_token(settings, "admin"))))


# -------------------------------------------------- with a real database


def register_and_log_in(client: TestClient, email: str = "ana@example.com") -> tuple[str, str]:
    """Returns the user's id and access token."""
    user_id = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "long enough"}
    ).json()["id"]
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "long enough"}
    ).json()["access_token"]
    return user_id, token


def test_me_returns_the_logged_in_user(db_client: TestClient) -> None:
    register_and_log_in(db_client, "ben@example.com")
    user_id, token = register_and_log_in(db_client, "ana@example.com")

    response = db_client.get(ME, headers=bearer(token))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == user_id
    assert body["email"] == "ana@example.com"
    assert set(body) == {"id", "email", "display_name", "created_at"}


def test_token_of_a_deleted_user_returns_401(
    db_client: TestClient, postgres_engine: Engine
) -> None:
    user_id, token = register_and_log_in(db_client)
    with Session(postgres_engine) as session:
        session.delete(session.get_one(models.User, uuid.UUID(user_id)))
        session.commit()

    # The token itself is still valid for 15 minutes, but its user is gone.
    assert_unauthorized(db_client.get(ME, headers=bearer(token)))


def test_valid_token_for_an_unknown_user_returns_401(
    db_client: TestClient, settings: Settings
) -> None:
    assert_unauthorized(db_client.get(ME, headers=bearer(make_token(settings, uuid.uuid4()))))
