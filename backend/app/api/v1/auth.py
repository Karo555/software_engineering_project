"""`/api/v1/auth`: registration. Login, refresh, logout and `/me` come in #20 and #21."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.db import models
from app.db.postgres import get_db
from app.errors import ApiError
from app.schemas.users import RegisterRequest, User

router = APIRouter(prefix="/auth", tags=["auth"])

# The unique index on lower(email), from the first migration.
EMAIL_INDEX = "uq_users_email_lower"


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    responses={409: {"description": "An account with this email already exists"}},
)
def register(body: RegisterRequest, db: Annotated[Session, Depends(get_db)]) -> User:
    """Create an account. The user still has to log in."""
    user = models.User(
        email=body.email,
        password_hash=hash_password(body.password),
        display_name=body.display_name,
    )
    db.add(user)
    try:
        # No check before the insert: the unique index also catches two sign-ups at once.
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # psycopg reports the violated constraint by name, so no matching on message text.
        diag = getattr(exc.orig, "diag", None)
        if diag is not None and diag.constraint_name == EMAIL_INDEX:
            raise ApiError(409, "conflict", "An account with this email already exists.") from None
        raise
    db.refresh(user)
    return User.model_validate(user)
