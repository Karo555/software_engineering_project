"""Login, refresh and logout under `/api/v1/auth` (#20)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.auth.passwords import needs_rehash, verify_password
from app.config import Settings
from app.db import models

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
COOKIE = "nodebook_refresh"

EMAIL = "ana@example.com"
PASSWORD = "long enough"


@pytest.fixture
def user_id(db_client: TestClient) -> str:
    response = db_client.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD})
    return response.json()["id"]


def log_in(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return client.post(LOGIN, json={"email": email, "password": password})


def send(client: TestClient, url: str, token: str) -> Response:
    """POST with this refresh token, instead of the one in the client's cookie jar."""
    client.cookies.clear()
    return client.post(url, headers={"Cookie": f"{COOKIE}={token}"})


def cookie_attributes(response: Response) -> set[str]:
    return {part.strip().lower() for part in response.headers["set-cookie"].split(";")[1:]}


def stored_tokens(engine: Engine) -> list[models.RefreshToken]:
    with Session(engine) as session:
        return list(session.scalars(select(models.RefreshToken)))


def expire_tokens(engine: Engine) -> None:
    with Session(engine) as session:
        session.execute(
            update(models.RefreshToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        session.commit()


def assert_session_over(response: Response) -> None:
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


# -------------------------------------------------------- no database needed


@pytest.mark.parametrize(
    "body", [{}, {"email": EMAIL}, {"email": "not-an-email", "password": PASSWORD}]
)
def test_invalid_login_body_is_rejected(client: TestClient, body: dict[str, str]) -> None:
    response = client.post(LOGIN, json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_refresh_without_a_cookie_returns_401(client: TestClient) -> None:
    assert_session_over(client.post(REFRESH))


def test_login_password_over_128_characters_is_rejected(client: TestClient) -> None:
    # No account can have one, since registration caps passwords at 128.
    response = client.post(LOGIN, json={"email": EMAIL, "password": "x" * 129})

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.password"


def test_logout_without_a_session_still_clears_the_cookie(client: TestClient) -> None:
    response = client.post(LOGOUT)

    assert response.status_code == 204
    assert {"max-age=0", "path=/api/v1/auth", "httponly"} <= cookie_attributes(response)


# -------------------------------------------------------------------- login


def test_login_returns_an_access_token_with_an_expiry(
    db_client: TestClient, user_id: str, settings: Settings
) -> None:
    response = log_in(db_client)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    claims = jwt.decode(
        body["access_token"], settings.jwt_secret.get_secret_value(), algorithms=["HS256"]
    )
    assert claims["sub"] == user_id
    assert claims["exp"] - claims["iat"] == body["expires_in"]


@pytest.mark.usefixtures("user_id")
def test_login_sets_the_refresh_cookie(db_client: TestClient) -> None:
    response = log_in(db_client)

    assert cookie_attributes(response) == {
        "httponly",
        "samesite=lax",
        "path=/api/v1/auth",
        "max-age=604800",
    }
    # Only in the cookie, where scripts can't read it.
    assert response.cookies[COOKIE] not in response.text


@pytest.mark.usefixtures("user_id")
def test_cookie_is_secure_when_configured(db_client: TestClient, app: FastAPI) -> None:
    app.state.settings = app.state.settings.model_copy(update={"cookie_secure": True})

    assert "secure" in cookie_attributes(log_in(db_client))
    assert "secure" in cookie_attributes(db_client.post(LOGOUT))


@pytest.mark.usefixtures("user_id")
def test_login_ignores_the_case_of_the_email(db_client: TestClient) -> None:
    assert log_in(db_client, email="ANA@Example.com").status_code == 200


@pytest.mark.usefixtures("user_id")
def test_unknown_email_and_wrong_password_look_the_same(db_client: TestClient) -> None:
    wrong_password = log_in(db_client, password="wrong password")
    unknown_email = log_in(db_client, email="nobody@example.com")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    assert "set-cookie" not in wrong_password.headers


@pytest.mark.usefixtures("user_id")
def test_only_a_hash_of_the_refresh_token_is_stored(
    db_client: TestClient, postgres_engine: Engine
) -> None:
    token = log_in(db_client).cookies[COOKIE]

    (stored,) = stored_tokens(postgres_engine)
    assert token not in stored.token_hash
    assert len(stored.token_hash) == 64


@pytest.mark.usefixtures("user_id")
def test_login_upgrades_an_old_password_hash(
    db_client: TestClient, postgres_engine: Engine
) -> None:
    old_hash = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1).hash(PASSWORD)
    with Session(postgres_engine) as session:
        session.execute(update(models.User).values(password_hash=old_hash))
        session.commit()

    assert log_in(db_client).status_code == 200

    with Session(postgres_engine) as session:
        new_hash = session.scalars(select(models.User.password_hash)).one()
    assert not needs_rehash(new_hash)
    assert verify_password(password_hash=new_hash, password=PASSWORD)


@pytest.mark.usefixtures("user_id")
def test_login_deletes_expired_tokens(db_client: TestClient, postgres_engine: Engine) -> None:
    log_in(db_client)
    expire_tokens(postgres_engine)

    log_in(db_client)

    assert len(stored_tokens(postgres_engine)) == 1


# ------------------------------------------------------------------ refresh


@pytest.mark.usefixtures("user_id")
def test_refresh_replaces_the_refresh_token(db_client: TestClient) -> None:
    first = log_in(db_client).cookies[COOKIE]

    response = db_client.post(REFRESH)  # the client sends the cookie it got at login
    assert response.status_code == 200
    assert response.json()["access_token"]
    second = response.cookies[COOKIE]
    assert second != first

    assert_session_over(send(db_client, REFRESH, first))
    assert send(db_client, REFRESH, second).status_code == 200


@pytest.mark.usefixtures("user_id")
def test_session_expires_after_inactivity(db_client: TestClient, postgres_engine: Engine) -> None:
    log_in(db_client)
    expire_tokens(postgres_engine)

    assert_session_over(db_client.post(REFRESH))


@pytest.mark.usefixtures("user_id")
def test_refreshing_restarts_the_inactivity_period(
    db_client: TestClient, postgres_engine: Engine
) -> None:
    log_in(db_client)
    (before,) = stored_tokens(postgres_engine)
    db_client.post(REFRESH)
    (after,) = stored_tokens(postgres_engine)

    assert after.expires_at > before.expires_at


def test_unknown_refresh_token_is_rejected(db_client: TestClient) -> None:
    assert_session_over(send(db_client, REFRESH, "made-up"))


@pytest.mark.usefixtures("user_id")
def test_failed_refresh_clears_the_cookie(db_client: TestClient, postgres_engine: Engine) -> None:
    log_in(db_client)
    expire_tokens(postgres_engine)

    response = db_client.post(REFRESH)

    assert_session_over(response)
    # Same path as when it was set, or the browser would keep the dead token.
    assert cookie_attributes(response) >= {"max-age=0", "path=/api/v1/auth", "httponly"}
    assert COOKIE not in db_client.cookies


def test_refreshed_token_belongs_to_the_right_user(
    db_client: TestClient, settings: Settings
) -> None:
    ids = {}
    for email in ("ana@example.com", "ben@example.com"):
        response = db_client.post(
            "/api/v1/auth/register", json={"email": email, "password": PASSWORD}
        )
        ids[email] = response.json()["id"]
    ana_token = log_in(db_client, "ana@example.com").cookies[COOKIE]
    log_in(db_client, "ben@example.com")  # Ben's session exists too

    response = send(db_client, REFRESH, ana_token)

    assert response.status_code == 200
    claims = jwt.decode(
        response.json()["access_token"],
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
    )
    assert claims["sub"] == ids["ana@example.com"]


@pytest.mark.usefixtures("user_id")
def test_simultaneous_refreshes_with_one_token_succeed_once(
    db_client: TestClient,
) -> None:
    token = log_in(db_client).cookies[COOKIE]
    db_client.cookies.clear()

    def refresh(_: int) -> int:
        return db_client.post(REFRESH, headers={"Cookie": f"{COOKIE}={token}"}).status_code

    with ThreadPoolExecutor(5) as pool:
        statuses = list(pool.map(refresh, range(5)))

    assert sorted(statuses) == [200, 401, 401, 401, 401]


def test_deleting_the_user_ends_the_session(
    db_client: TestClient, postgres_engine: Engine, user_id: str
) -> None:
    log_in(db_client)
    with Session(postgres_engine) as session:
        session.delete(session.get_one(models.User, user_id))
        session.commit()

    assert_session_over(db_client.post(REFRESH))


# ------------------------------------------------------------------- logout


@pytest.mark.usefixtures("user_id")
def test_logout_revokes_the_token_and_clears_the_cookie(
    db_client: TestClient, postgres_engine: Engine
) -> None:
    token = log_in(db_client).cookies[COOKIE]

    response = db_client.post(LOGOUT)

    assert response.status_code == 204
    assert cookie_attributes(response) >= {"max-age=0", "path=/api/v1/auth", "httponly"}
    assert COOKIE not in db_client.cookies
    assert stored_tokens(postgres_engine) == []
    assert_session_over(send(db_client, REFRESH, token))


@pytest.mark.usefixtures("user_id")
def test_logout_leaves_other_sessions_alone(db_client: TestClient) -> None:
    other_device = log_in(db_client).cookies[COOKIE]
    this_device = log_in(db_client).cookies[COOKIE]

    send(db_client, LOGOUT, this_device)

    assert send(db_client, REFRESH, other_device).status_code == 200


def test_logout_with_an_unknown_token_returns_204(db_client: TestClient) -> None:
    assert send(db_client, LOGOUT, "made-up").status_code == 204
