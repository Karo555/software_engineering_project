"""`GET /health`: the status of the API and its databases, for Docker's health check."""

import asyncio
import logging
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.db import neo4j, postgres

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])

# Longer than the drivers' own timeouts, so this only fires if one of them hangs.
CHECK_TIMEOUT_SECONDS = 5

CheckStatus = Literal["ok", "down"]


class HealthChecks(BaseModel):
    api: CheckStatus
    neo4j: CheckStatus
    postgres: CheckStatus


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    checks: HealthChecks


async def _check(name: str, ping: Callable[[Any], None], client: Any) -> CheckStatus:
    try:
        # The drivers are synchronous, so run them in a thread to keep the event loop free.
        await asyncio.wait_for(asyncio.to_thread(ping, client), CHECK_TIMEOUT_SECONDS)
    except Exception:
        # Logged for us, but never returned: the error could reveal hosts or credentials.
        logger.warning("%s health check failed", name, exc_info=True)
        return "down"
    return "ok"


@router.get(
    "/health",
    summary="Report the status of the API and its databases",
    response_model=Health,
    responses={503: {"model": Health, "description": "At least one dependency is down"}},
)
async def health(request: Request) -> JSONResponse:
    """Returns 200 when every check is `ok`, and 503 with the same body when any is down."""
    neo4j_status, postgres_status = await asyncio.gather(
        _check("Neo4j", neo4j.ping, request.app.state.neo4j),
        _check("PostgreSQL", postgres.ping, request.app.state.postgres),
    )
    checks = HealthChecks(api="ok", neo4j=neo4j_status, postgres=postgres_status)
    all_ok = neo4j_status == "ok" and postgres_status == "ok"
    body = Health(status="ok" if all_ok else "degraded", checks=checks)
    return JSONResponse(body.model_dump(), status_code=200 if all_ok else 503)
