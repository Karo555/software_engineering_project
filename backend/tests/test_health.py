import time

import pytest
from fastapi.testclient import TestClient

from app.api import health
from app.db import neo4j, postgres


def _ok(_: object) -> None:
    pass


def _fail(_: object) -> None:
    raise ConnectionError("could not connect to db.internal:5432 as admin")


@pytest.fixture
def all_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(neo4j, "ping", _ok)
    monkeypatch.setattr(postgres, "ping", _ok)


@pytest.mark.usefixtures("all_up")
def test_health_is_ok_when_both_databases_are_up(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {"api": "ok", "neo4j": "ok", "postgres": "ok"},
    }


@pytest.mark.parametrize(
    ("down", "expected_checks"),
    [
        ("neo4j", {"api": "ok", "neo4j": "down", "postgres": "ok"}),
        ("postgres", {"api": "ok", "neo4j": "ok", "postgres": "down"}),
    ],
)
@pytest.mark.usefixtures("all_up")
def test_health_is_degraded_with_503_when_a_database_is_down(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    down: str,
    expected_checks: dict[str, str],
) -> None:
    monkeypatch.setattr(neo4j if down == "neo4j" else postgres, "ping", _fail)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "checks": expected_checks}


def test_health_does_not_reveal_error_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(neo4j, "ping", _fail)
    monkeypatch.setattr(postgres, "ping", _fail)

    response = client.get("/health")

    assert response.status_code == 503
    assert "db.internal" not in response.text
    assert "admin" not in response.text


@pytest.mark.usefixtures("all_up")
def test_health_reports_a_hanging_database_as_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health, "CHECK_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(postgres, "ping", lambda _: time.sleep(1))

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["checks"]["postgres"] == "down"


def test_health_reports_down_against_an_unreachable_database(client: TestClient) -> None:
    # The real pings, against port 1 from the `settings` fixture, where nothing listens.
    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["checks"] == {"api": "ok", "neo4j": "down", "postgres": "down"}
