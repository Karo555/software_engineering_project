"""Neo4j connection: the driver, sessions and the database schema.

The nodes and their properties are drawn in docs/diagrams/data-model.drawio.
"""

from collections.abc import Iterator
from typing import Any

from fastapi import Request
from neo4j import Driver, GraphDatabase, Record, Session

from app.config import Settings

TIMEOUT_SECONDS = 3

# Length of a note's embedding. 384 is what the small sentence-transformers models
# (such as all-MiniLM-L6-v2) produce.
EMBEDDING_DIMENSIONS = 384
VECTOR_INDEX_NAME = "note_embedding"

# `IF NOT EXISTS` makes these safe to run on every start-up. It also means that editing a
# statement doesn't change an existing database: drop the old constraint or index first.
SCHEMA_STATEMENTS = [
    "CREATE CONSTRAINT note_id_unique IF NOT EXISTS FOR (n:Note) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT concept_id_unique IF NOT EXISTS FOR (c:Concept) REQUIRE c.id IS UNIQUE",
    # Each user has their own concepts, so a name only has to be unique per user.
    """
    CREATE CONSTRAINT concept_user_name_unique IF NOT EXISTS
    FOR (c:Concept) REQUIRE (c.user_id, c.normalized_name) IS UNIQUE
    """,
    # Almost every query filters notes by user.
    "CREATE INDEX note_user_id IF NOT EXISTS FOR (n:Note) ON (n.user_id)",
    f"""
    CREATE VECTOR INDEX {VECTOR_INDEX_NAME} IF NOT EXISTS
    FOR (n:Note) ON n.embedding
    OPTIONS {{indexConfig: {{
        `vector.dimensions`: {EMBEDDING_DIMENSIONS},
        `vector.similarity_function`: 'cosine'
    }}}}
    """,
]


def create_driver(settings: Settings) -> Driver:
    """Create the driver. It connects lazily, so this works even if Neo4j is down."""
    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        connection_timeout=TIMEOUT_SECONDS,
        connection_acquisition_timeout=TIMEOUT_SECONDS,
    )


def create_schema(driver: Driver) -> None:
    """Create the constraints and indexes that don't exist yet. Raises if Neo4j is down."""
    with driver.session() as session:
        for statement in SCHEMA_STATEMENTS:
            session.run(statement).consume()


def get_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed when the request is done."""
    with request.app.state.neo4j.session() as session:
        yield session


def ping(driver: Driver) -> None:
    """Run a trivial query. Raises if Neo4j is unreachable or rejects the credentials."""
    # A plain session, not `execute_query`: that retries for up to 30 seconds when Neo4j is
    # down, which would make the health check hang instead of reporting "down".
    with driver.session() as session:
        session.run("RETURN 1").consume()


def to_python(value: Any) -> Any:
    """Convert Neo4j's date and time types to Python's, inside dicts and lists too."""
    if isinstance(value, dict):
        return {key: to_python(item) for key, item in value.items()}
    if isinstance(value, list):
        return [to_python(item) for item in value]
    to_native = getattr(value, "to_native", None)
    return to_native() if callable(to_native) else value


def write_one(session: Session, query: str, **params: Any) -> Record | None:
    """Run one write query in a managed transaction and return its single row, or None.

    Writes that lock more than one thing (a note and its links) can deadlock with each other
    when they touch the same note in opposite orders. Neo4j then aborts one of them with a
    transient error; `execute_write` retries it, where a bare `session.run` would raise a 500.
    The query must be safe to run again, which any single query is: a failed try is rolled back.
    """
    return session.execute_write(lambda tx: tx.run(query, params).single())
