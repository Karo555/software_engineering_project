"""`/api/v1/auth`: registration, login, refresh, logout and the current user."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser
from app.auth.passwords import hash_password, needs_rehash, verify_password
from app.auth.tokens import (
    create_access_token,
    create_refresh_token,
    revoke_refresh_token,
    use_refresh_token,
)
from app.config import Settings
from app.db import models
from app.db.postgres import get_db
from app.errors import ApiError
from app.rate_limit import LOGIN_PER_EMAIL, LOGIN_PER_IP, REGISTER_PER_IP, client_ip, enforce
from app.schemas.users import LoginRequest, RegisterRequest, Token, User

router = APIRouter(prefix="/auth", tags=["auth"])

# The unique index on lower(email), from the first migration.
EMAIL_INDEX = "uq_users_email_lower"

REFRESH_COOKIE = "nodebook_refresh"
COOKIE_PATH = "/api/v1/auth"  # the browser sends the cookie only to these endpoints

# Checked when the email is unknown, so that login takes as long as for a wrong password.
# Otherwise the response time would reveal which emails are registered.
_DUMMY_HASH = hash_password("not a real password")

_RATE_LIMITED = {
    "description": "Too many attempts. Retry after the seconds in `Retry-After`.",
    "headers": {"Retry-After": {"schema": {"type": "integer"}}},
}

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    responses={
        409: {"description": "An account with this email already exists"},
        429: _RATE_LIMITED,
    },
)
def register(
    body: RegisterRequest, request: Request, db: Annotated[Session, Depends(get_db)]
) -> User:
    """Create an account. The user still has to log in."""
    # Before hashing, which is the expensive part.
    enforce(request, (f"register:ip:{client_ip(request)}", REGISTER_PER_IP))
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


@router.post(
    "/login",
    summary="Log in and start a session",
    responses={401: {"description": "Unknown email or wrong password"}, 429: _RATE_LIMITED},
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> Token:
    """Returns an access token and sets the refresh-token cookie."""
    # Before the password check: per IP against floods, per email against guessing one
    # account's password from many addresses. Lowercased like the lookup below.
    enforce(
        request,
        (f"login:ip:{client_ip(request)}", LOGIN_PER_IP),
        (f"login:email:{body.email.lower()}", LOGIN_PER_EMAIL),
    )
    # lower(email) matches the unique index, so the case typed at login doesn't matter.
    user = db.scalar(
        select(models.User).where(func.lower(models.User.email) == func.lower(body.email))
    )
    password_hash = user.password_hash if user else _DUMMY_HASH
    password_ok = verify_password(password_hash=password_hash, password=body.password)
    if user is None or not password_ok:
        raise ApiError(401, "invalid_credentials", "Invalid email or password.")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    return _start_session(request.app.state.settings, response, db, user.id)


@router.post(
    "/refresh",
    summary="Get a new access token",
    responses={401: {"description": "The session has ended"}},
)
def refresh(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    refresh_token: RefreshCookie = None,
) -> Token:
    """Swaps the refresh-token cookie for a new one, and returns a new access token."""
    settings = request.app.state.settings
    user_id = use_refresh_token(db, refresh_token) if refresh_token else None
    if user_id is None:
        # Clear the cookie, so the browser stops sending a token that can't work. It goes on
        # the error itself: the error handler builds a new response, without `response`.
        raise ApiError(
            401,
            "unauthorized",
            "Your session has expired. Please log in again.",
            headers={"Set-Cookie": _clear_cookie_header(settings)},
        )
    return _start_session(settings, response, db, user_id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Log out")
def logout(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    refresh_token: RefreshCookie = None,
) -> None:
    """Revokes the refresh token and clears the cookie. Works without a session too."""
    if refresh_token:
        revoke_refresh_token(db, refresh_token)
        db.commit()
    response.headers["Set-Cookie"] = _clear_cookie_header(request.app.state.settings)


@router.get(
    "/me",
    summary="Get the logged-in user",
    responses={401: {"description": "Missing, invalid or expired access token"}},
)
def me(user: CurrentUser) -> User:
    return User.model_validate(user)


def _clear_cookie_header(settings: Settings) -> str:
    """The Set-Cookie value that deletes the refresh cookie.

    Same path and flags as when it was set, or the browser keeps it.
    """
    response = Response()
    response.delete_cookie(
        REFRESH_COOKIE,
        path=COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response.headers["set-cookie"]


def _start_session(
    settings: Settings, response: Response, db: Session, user_id: uuid.UUID
) -> Token:
    """Create both tokens, commit, and set the cookie."""
    refresh_token = create_refresh_token(db, user_id, settings)
    db.commit()
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=settings.refresh_token_idle_minutes * 60,
        path=COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return Token(
        access_token=create_access_token(user_id, settings),
        expires_in=settings.access_token_expire_minutes * 60,
    )
