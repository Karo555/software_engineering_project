import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from fastapi.testclient import TestClient
from neo4j import Driver, GraphDatabase
from neo4j import Session as Neo4jSession
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import neo4j
from app.db.models import Base
from app.db.neo4j import create_schema as create_neo4j_schema  # before tests patch it
from app.db.postgres import get_db
from app.main import create_app

FRONTEND_ORIGIN = "http://localhost:5173"
BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def settings() -> Settings:
    # Passed explicitly, so the tests don't depend on the environment or a .env file.
    # Both databases point at port 1, where nothing listens, so a test that reaches the real
    # drivers by mistake fails fast. Not the default ports: CI runs a Postgres on 5432 for
    # the TEST_DATABASE_URL tests, and those use their own engine.
    return Settings(
        postgres_user="nodebook",
        postgres_password="postgres-password",
        postgres_db="nodebook",
        postgres_host="127.0.0.1",
        postgres_port=1,
        neo4j_uri="bolt://127.0.0.1:1",
        neo4j_password="neo4j-password",
        jwt_secret="x" * 32,
        cors_origins=FRONTEND_ORIGIN,
        # TestClient talks plain HTTP, and httpx doesn't send a Secure cookie over HTTP.
        cookie_secure=False,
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


@pytest.fixture(scope="session")
def postgres_engine() -> Iterator[Engine]:
    """A real PostgreSQL for tests that need one, from `TEST_DATABASE_URL`.

    Skipped when it isn't set. Use a throwaway database: every test empties the tables.
    CI sets it; locally, for example:

        docker run --rm -d -p 127.0.0.1:55432:5432 -e POSTGRES_PASSWORD=test postgres:17-alpine
        TEST_DATABASE_URL=postgresql+psycopg://postgres:test@127.0.0.1:55432/postgres pytest
    """
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    engine = create_engine(url)
    # The schema comes from the migrations, not the models, so the tests also catch the two
    # drifting apart (for example a missing unique index on lower(email)).
    config = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        alembic_command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_client(app: FastAPI, postgres_engine: Engine) -> Iterator[TestClient]:
    """Like `client`, but requests use the test database, emptied before each test."""
    with postgres_engine.begin() as connection:
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))

    def get_test_db() -> Iterator[Session]:
        with Session(postgres_engine) as session:
            yield session

    app.dependency_overrides[get_db] = get_test_db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def neo4j_driver() -> Iterator[Driver]:
    """A real Neo4j for tests that need one, from `TEST_NEO4J_URI`.

    Skipped when it isn't set. Use a throwaway database: every test deletes all nodes.
    The password comes from `TEST_NEO4J_PASSWORD`; the user is `neo4j`. Locally, for example:

        docker run --rm -d -p 127.0.0.1:17687:7687 -e NEO4J_AUTH=neo4j/test-password neo4j:5.26
        TEST_NEO4J_URI=bolt://127.0.0.1:17687 TEST_NEO4J_PASSWORD=test-password pytest
    """
    uri = os.environ.get("TEST_NEO4J_URI")
    if not uri:
        pytest.skip("TEST_NEO4J_URI is not set")
    driver = GraphDatabase.driver(uri, auth=("neo4j", os.environ.get("TEST_NEO4J_PASSWORD", "")))
    create_neo4j_schema(driver)  # the real constraints and indexes
    yield driver
    driver.close()


@pytest.fixture
def neo4j_session(neo4j_driver: Driver) -> Iterator[Neo4jSession]:
    """A Neo4j session on an empty database."""
    with neo4j_driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n").consume()
        yield session


@pytest.fixture
def api_client(
    app: FastAPI, db_client: TestClient, neo4j_driver: Driver, neo4j_session: Neo4jSession
) -> TestClient:
    """Like `db_client`, but Neo4j requests also go to the test database (emptied first)."""

    def get_test_session() -> Iterator[Neo4jSession]:
        with neo4j_driver.session() as session:
            yield session

    app.dependency_overrides[neo4j.get_session] = get_test_session
    return db_client
