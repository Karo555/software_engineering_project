"""Neo4j driver. The connection layer, constraints and vector index come in #18."""

from neo4j import Driver, GraphDatabase

from app.config import Settings

TIMEOUT_SECONDS = 3


def create_driver(settings: Settings) -> Driver:
    """Create the driver. It connects lazily, so this works even if Neo4j is down."""
    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        connection_timeout=TIMEOUT_SECONDS,
        connection_acquisition_timeout=TIMEOUT_SECONDS,
    )


def ping(driver: Driver) -> None:
    """Run a trivial query. Raises if Neo4j is unreachable or rejects the credentials."""
    # A plain session, not `execute_query`: that retries for up to 30 seconds when Neo4j is
    # down, which would make the health check hang instead of reporting "down".
    with driver.session() as session:
        session.run("RETURN 1").consume()
