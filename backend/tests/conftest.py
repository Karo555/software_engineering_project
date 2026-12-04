from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import neo4j
from app.main import create_app

FRONTEND_ORIGIN = "http://localhost:5173"


@pytest.fixture
def settings() -> Settings:
    # Passed explicitly, so the tests don't depend on the environment or a .env file.
    return Settings(
        postgres_user="nodebook",
        postgres_password="postgres-password",
        postgres_db="nodebook",
        neo4j_password="neo4j-password",
        jwt_secret="x" * 32,
        cors_origins=FRONTEND_ORIGIN,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture(autouse=True)
def no_schema_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    # Creating the schema at start-up needs a running Neo4j, so tests skip it.
    monkeypatch.setattr(neo4j, "create_schema", lambda _: None)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # The context manager runs the lifespan. The drivers connect lazily, so no database
    # is needed unless a test pings one.
    with TestClient(app) as test_client:
        yield test_client
