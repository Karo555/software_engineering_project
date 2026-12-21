"""PostgreSQL engine and per-request sessions. The tables are in `models.py`."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.config import Settings

TIMEOUT_SECONDS = 3


def create_db_engine(settings: Settings) -> Engine:
    """Create the engine. It connects lazily, so this works even if PostgreSQL is down."""
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": TIMEOUT_SECONDS},
    )


def ping(engine: Engine) -> None:
    """Run a trivial query. Raises if PostgreSQL is unreachable or rejects the credentials."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: a database session for one request, closed afterwards."""
    with Session(request.app.state.postgres) as session:
        yield session
