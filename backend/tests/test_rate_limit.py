"""Rate limits on register and login (#42).

The limiter itself is tested with a fake clock and needs no database; the endpoint tests use
the test PostgreSQL database.
"""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import rate_limit
from app.rate_limit import (
    LOGIN_PER_EMAIL,
    LOGIN_PER_IP,
    REGISTER_PER_IP,
    Limit,
    RateLimiter,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


# ------------------------------------------------------------------ limiter


def test_allows_up_to_the_limit_then_says_how_long_to_wait(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(3, 60)

    assert [limiter.hit(("k", limit)) for _ in range(3)] == [None, None, None]
    clock.now += 10
    assert limiter.hit(("k", limit)) == 50


def test_window_slides(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(2, 60)
    limiter.hit(("k", limit))
    clock.now += 30
    limiter.hit(("k", limit))

    clock.now += 30  # the first hit has just expired, the second hasn't
    assert limiter.hit(("k", limit)) is None
    assert limiter.hit(("k", limit)) == 30


def test_refused_requests_are_not_counted(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(1, 60)
    limiter.hit(("k", limit))
    for _ in range(100):
        clock.now += 0.5
        limiter.hit(("k", limit))

    clock.now = 1000.0 + 60
    assert limiter.hit(("k", limit)) is None


def test_wait_is_at_least_one_second(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(1, 60)
    limiter.hit(("k", limit))
    clock.now += 59.9

    assert limiter.hit(("k", limit)) == 1


def test_keys_are_counted_separately(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(1, 60)
    limiter.hit(("a", limit))

    assert limiter.hit(("b", limit)) is None
    assert limiter.hit(("a", limit)) is not None


def test_expired_keys_are_forgotten(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(5, 60)
    limiter.hit(("old", limit))
    clock.now += 61
    for i in range(rate_limit._SWEEP_EVERY):
        limiter.hit((f"new-{i % 10}", limit))

    assert "old" not in limiter._hits
    assert "new-0" in limiter._hits


def test_threads_cannot_exceed_the_limit() -> None:
    limiter = RateLimiter()
    limit = Limit(25, 60)

    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda _: limiter.hit(("k", limit)), range(200)))

    assert results.count(None) == 25


def test_a_refused_request_uses_up_no_other_limit(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    narrow, wide = Limit(1, 60), Limit(3, 60)
    limiter.hit(("ip", narrow))

    for _ in range(10):
        assert limiter.hit(("ip", narrow), ("email", wide)) == 60

    # The email limit was never touched, so all 3 of its requests are still free.
    assert [limiter.hit(("email", wide)) for _ in range(4)] == [None, None, None, 60]


def test_wait_is_the_longest_among_the_refusing_limits(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limiter.hit(("a", Limit(1, 60)), ("b", Limit(1, 300)))
    clock.now += 10

    assert limiter.hit(("a", Limit(1, 60)), ("b", Limit(1, 300))) == 290
    clock.now += 290
    assert limiter.hit(("a", Limit(1, 60)), ("b", Limit(1, 300))) is None


def test_refused_requests_add_no_keys(clock: FakeClock) -> None:
    limiter = RateLimiter(clock)
    limit = Limit(1, 60)
    limiter.hit(("ip", limit))

    for i in range(5000):
        limiter.hit(("ip", limit), (f"made-up-{i}@example.com", limit))

    assert list(limiter._hits) == ["ip"]


# -------------------------------------------------------------- endpoints

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"


@pytest.fixture
def limited(app: FastAPI, clock: FakeClock) -> FakeClock:
    """Give the app a limiter on the fake clock, so a test can let the window pass."""
    app.state.rate_limiter = RateLimiter(clock)
    return clock


def register(client: TestClient, email: str):
    return client.post(REGISTER, json={"email": email, "password": "long enough"})


def login(client: TestClient, email: str, password: str = "long enough"):
    return client.post(LOGIN, json={"email": email, "password": password})


def assert_rate_limited(response) -> None:
    assert response.status_code == 429
    wait = int(response.headers["Retry-After"])
    assert wait >= 1
    assert response.json() == {
        "error": {
            "code": "rate_limited",
            "message": f"Too many requests. Try again in {wait} seconds.",
        }
    }


def test_register_is_limited_per_ip(db_client: TestClient, limited: FakeClock) -> None:
    for i in range(REGISTER_PER_IP.requests):
        assert register(db_client, f"user{i}@example.com").status_code == 201

    response = register(db_client, "one-more@example.com")

    assert_rate_limited(response)
    assert int(response.headers["Retry-After"]) == REGISTER_PER_IP.seconds
    limited.now += REGISTER_PER_IP.seconds
    assert register(db_client, "one-more@example.com").status_code == 201


def test_refused_register_never_hashes_the_password(
    db_client: TestClient, limited: FakeClock
) -> None:
    for i in range(REGISTER_PER_IP.requests):
        register(db_client, f"user{i}@example.com")

    with patch("app.api.v1.auth.hash_password") as hash_password:
        assert_rate_limited(register(db_client, "one-more@example.com"))
    hash_password.assert_not_called()


def test_login_is_limited_per_email(db_client: TestClient, limited: FakeClock) -> None:
    register(db_client, "ana@example.com")
    register(db_client, "ben@example.com")
    for _ in range(LOGIN_PER_EMAIL.requests):
        assert login(db_client, "ana@example.com", "wrong password").status_code == 401

    # Refused even with the right password, and whatever the case of the email.
    assert_rate_limited(login(db_client, "ana@example.com"))
    assert_rate_limited(login(db_client, "ANA@example.com"))
    # Another account from the same address still works.
    assert login(db_client, "ben@example.com").status_code == 200

    limited.now += LOGIN_PER_EMAIL.seconds
    assert login(db_client, "ana@example.com").status_code == 200


def test_login_is_limited_per_ip(db_client: TestClient, limited: FakeClock) -> None:
    for i in range(LOGIN_PER_IP.requests):
        assert login(db_client, f"nobody{i}@example.com").status_code == 401

    assert_rate_limited(login(db_client, "someone-else@example.com"))


def test_login_refused_per_ip_leaves_the_email_limit_unused(
    db_client: TestClient, limited: FakeClock
) -> None:
    register(db_client, "ana@example.com")
    for i in range(LOGIN_PER_IP.requests):
        login(db_client, f"nobody{i}@example.com")
    for _ in range(LOGIN_PER_EMAIL.requests):
        assert_rate_limited(login(db_client, "ana@example.com"))

    limited.now += LOGIN_PER_IP.seconds
    # All of Ana's email limit is still free: these never got near her password.
    for _ in range(LOGIN_PER_EMAIL.requests - 1):
        assert login(db_client, "ana@example.com", "wrong password").status_code == 401
    assert login(db_client, "ana@example.com").status_code == 200


def test_refused_login_never_checks_the_password(db_client: TestClient, limited: FakeClock) -> None:
    for _ in range(LOGIN_PER_EMAIL.requests):
        login(db_client, "ana@example.com", "wrong password")

    with patch("app.api.v1.auth.verify_password") as verify_password:
        assert_rate_limited(login(db_client, "ana@example.com"))
    verify_password.assert_not_called()


def test_invalid_bodies_are_not_counted(db_client: TestClient, limited: FakeClock) -> None:
    for _ in range(LOGIN_PER_IP.requests + 5):
        assert db_client.post(LOGIN, json={"email": "not an email"}).status_code == 422

    assert login(db_client, "ana@example.com").status_code == 401  # not 429


def test_browser_can_read_retry_after(db_client: TestClient, limited: FakeClock) -> None:
    for _ in range(LOGIN_PER_EMAIL.requests):
        login(db_client, "ana@example.com", "wrong password")

    response = db_client.post(
        LOGIN,
        json={"email": "ana@example.com", "password": "long enough"},
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 429
    assert "retry-after" in response.headers["access-control-expose-headers"].lower()


def test_429_is_in_the_openapi_schema(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    for path in (REGISTER, LOGIN):
        response = paths[path]["post"]["responses"]["429"]
        assert "Retry-After" in response["headers"]
