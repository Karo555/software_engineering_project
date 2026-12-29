"""Routes under `/api/v1`, as listed in `docs/api/openapi.yaml`.

Each feature adds its own router module here and includes it below.
"""

from fastapi import APIRouter

from app.api.v1 import auth, graph, notes, suggestions

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(notes.router)
router.include_router(suggestions.router)
router.include_router(graph.router)
