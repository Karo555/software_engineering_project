"""`POST /api/v1/auth/register` (#19)."""

import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.auth.passwords import verify_password
from app.db import models

URL = "/api/v1/auth/register"


def _fields(response) -> dict[str, str]:
    return {d["field"]: d["message"] for d in response.json()["error"]["details"]}


# ------------------------------------------------- validation (no database needed)


@pytest.mark.parametrize("email", ["", "not-an-email", "ana@", "@example.com", "ana example.com"])
def test_invalid_email_is_rejected(client: TestClient, email: str) -> None:
    response = client.post(URL, json={"email": email, "password": "long enough"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "body.email" in _fields(response)


def test_password_under_8_characters_is_rejected_with_a_clear_message(client: TestClient) -> None:
    response = client.post(URL, json={"email": "ana@example.com", "password": "1234567"})

    assert response.status_code == 422
    assert _fields(response) == {"body.password": "String should have at least 8 characters"}
    assert "1234567" not in response.text


def test_password_over_128_characters_is_rejected(client: TestClient) -> None:
    response = client.post(URL, json={"email": "ana@example.com", "password": "x" * 129})

    assert response.status_code == 422
    assert "body.password" in _fields(response)


def test_missing_fields_are_listed(client: TestClient) -> None:
    response = client.post(URL, json={})

    assert response.status_code == 422
    assert set(_fields(response)) == {"body.email", "body.password"}


@pytest.mark.parametrize("display_name", ["", "   ", "x" * 101])
def test_invalid_display_name_is_rejected(client: TestClient, display_name: str) -> None:
    response = client.post(
        URL,
        json={"email": "ana@example.com", "password": "long enough", "display_name": display_name},
    )

    assert response.status_code == 422
    assert "body.display_name" in _fields(response)


# ---------------------------------------------------------- with a real database


def test_register_creates_the_user(db_client: TestClient, postgres_engine: Engine) -> None:
    response = db_client.post(
        URL,
        json={"email": "ana@example.com", "password": "long enough", "display_name": " Ana "},
    )

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "display_name", "created_at"}
    assert body["email"] == "ana@example.com"
    assert body["display_name"] == "Ana"
    uuid.UUID(body["id"])
    datetime.fromisoformat(body["created_at"])

    with Session(postgres_engine) as session:
        user = session.scalars(select(models.User)).one()
    assert str(user.id) == body["id"]
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(password_hash=user.password_hash, password="long enough")


def test_display_name_is_optional(db_client: TestClient) -> None:
    response = db_client.post(URL, json={"email": "ana@example.com", "password": "long enough"})

    assert response.status_code == 201
    assert response.json()["display_name"] is None


def test_response_never_includes_the_password_or_its_hash(db_client: TestClient) -> None:
    response = db_client.post(URL, json={"email": "ana@example.com", "password": "long enough"})

    assert "long enough" not in response.text
    assert "argon2" not in response.text
    assert "password" not in response.text


@pytest.mark.parametrize("second_email", ["ana@example.com", "ANA@Example.com"])
def test_duplicate_email_returns_409(db_client: TestClient, second_email: str) -> None:
    db_client.post(URL, json={"email": "ana@example.com", "password": "long enough"})

    response = db_client.post(URL, json={"email": second_email, "password": "another one"})

    assert response.status_code == 409
    assert response.json() == {
        "error": {"code": "conflict", "message": "An account with this email already exists."}
    }


def test_duplicate_does_not_change_the_existing_account(
    db_client: TestClient, postgres_engine: Engine
) -> None:
    db_client.post(URL, json={"email": "ana@example.com", "password": "original password"})
    db_client.post(URL, json={"email": "ana@example.com", "password": "attacker password"})

    with Session(postgres_engine) as session:
        (user,) = session.scalars(select(models.User)).all()
    assert verify_password(password_hash=user.password_hash, password="original password")
