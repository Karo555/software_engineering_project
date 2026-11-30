"""Routes under `/api/v1`, as listed in `docs/api/openapi.yaml`.

Each feature adds its own router module here and includes it below, for example:

    from app.api.v1 import notes
    router.include_router(notes.router)
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1")
