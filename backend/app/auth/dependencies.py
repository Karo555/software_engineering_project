"""The current user, from the `Authorization: Bearer <access token>` header.

Every endpoint except the public ones (`/health` and register, login, refresh and logout)
takes `CurrentUser`, so it gets the user or the request is refused with 401. The test in
`tests/test_auth_dependency.py` fails if a route under `/api/v1` doesn't.

    @router.get("/notes")
    def list_notes(user: CurrentUser, ...): ...
"""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.tokens import decode_access_token
from app.db import models
from app.db.postgres import get_db
from app.errors import ApiError

# auto_error=False: a missing header gets our 401 in the shared error format, not FastAPI's 403.
# It also adds the "Authorize" button to the docs at /docs.
_bearer = HTTPBearer(auto_error=False, description="The access token from login or refresh.")


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> models.User:
    user_id = None
    if credentials is not None:
        user_id = decode_access_token(credentials.credentials, request.app.state.settings)
    # Access tokens aren't stored, so check the user still exists: after an account is
    # deleted, its tokens must stop working straight away, not when they expire.
    user = db.get(models.User, user_id) if user_id is not None else None
    if user is None:
        raise ApiError(
            401,
            "unauthorized",
            "Your session has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[models.User, Depends(get_current_user)]
