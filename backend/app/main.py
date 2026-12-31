"""The FastAPI application.

Uvicorn calls the factory: `uvicorn app.main:create_app --factory`. Settings are read and
validated when the app is created, so a missing or invalid one stops it at start-up.
Interactive API docs are served at `/docs`.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, v1
from app.config import Settings, get_settings
from app.db import neo4j, postgres
from app.errors import UnhandledErrorMiddleware, register_error_handlers
from app.logging_config import configure_logging
from app.rate_limit import RateLimiter


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.neo4j = neo4j.create_driver(settings)
        app.state.postgres = postgres.create_db_engine(settings)
        try:
            # Fails the start-up if Neo4j is unreachable: without the constraints, duplicate
            # data could be written. Docker Compose waits for Neo4j to be healthy first.
            neo4j.create_schema(app.state.neo4j)
            yield
        finally:
            app.state.neo4j.close()
            app.state.postgres.dispose()

    app = FastAPI(title="Nodebook API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.rate_limiter = RateLimiter()

    register_error_handlers(app)
    # Starlette wraps middleware in reverse order of adding, so this one ends up inside CORS
    # and 500 responses still get CORS headers.
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,  # never "*": credentials are allowed
        allow_credentials=True,  # the refresh token is a cookie
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],  # so the client can read it on a 429
    )

    app.include_router(health.router)
    app.include_router(v1.router)
    return app
