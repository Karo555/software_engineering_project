"""Checks on the Neo4j connection layer that need no database."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from app.db import neo4j
from app.main import create_app

# Saved at import, before conftest.py replaces it for each test.
create_schema = neo4j.create_schema


def schema_text() -> str:
    return " ".join(" ".join(neo4j.SCHEMA_STATEMENTS).split())


def test_schema_has_the_uniqueness_constraints():
    assert "FOR (n:Note) REQUIRE n.id IS UNIQUE" in schema_text()
    assert "FOR (c:Concept) REQUIRE (c.user_id, c.normalized_name) IS UNIQUE" in schema_text()


def test_schema_has_the_vector_index_on_note_embeddings():
    assert "CREATE VECTOR INDEX note_embedding" in schema_text()
    assert "FOR (n:Note) ON n.embedding" in schema_text()
    assert "`vector.dimensions`: 384" in schema_text()


def test_create_schema_runs_every_statement():
    driver = MagicMock()

    create_schema(driver)

    session = driver.session.return_value.__enter__.return_value
    assert [call.args[0] for call in session.run.call_args_list] == neo4j.SCHEMA_STATEMENTS


def test_every_statement_can_run_again():
    assert all("IF NOT EXISTS" in statement for statement in neo4j.SCHEMA_STATEMENTS)


def test_app_creates_the_schema_on_start_up(app, monkeypatch: pytest.MonkeyPatch):
    fake = MagicMock()
    monkeypatch.setattr(neo4j, "create_schema", fake)

    with TestClient(app):
        fake.assert_called_once_with(app.state.neo4j)


def test_app_does_not_start_when_neo4j_is_unreachable(settings, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(neo4j, "create_schema", create_schema)
    # Port 1 has nothing listening, even when a local Neo4j is running.
    unreachable = settings.model_copy(update={"neo4j_uri": "bolt://localhost:1"})

    with pytest.raises(ServiceUnavailable), TestClient(create_app(unreachable)):
        pass


def test_get_session_closes_the_session():
    request = MagicMock()
    context = request.app.state.neo4j.session.return_value

    dependency = neo4j.get_session(request)
    assert next(dependency) is context.__enter__.return_value
    context.__exit__.assert_not_called()

    dependency.close()
    context.__exit__.assert_called_once()
