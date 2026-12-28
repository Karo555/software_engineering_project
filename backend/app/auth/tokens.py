"""Access and refresh tokens. See "Sessions" in `docs/api/README.md`.

- The access token is a short-lived JWT that isn't stored, so it can't be revoked.
- The refresh token is a random string. Only its hash is stored, so a leaked database can't be
  used to log in. It works once: every refresh replaces it.

The functions that change tokens don't commit; the caller does.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import RefreshToken


def create_access_token(user_id: uuid.UUID, settings: Settings) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(
        claims, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm
    )


def decode_access_token(token: str, settings: Settings) -> uuid.UUID | None:
    """The user id from a valid access token, or None if it's expired, forged or malformed."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],  # never trust the token's own "alg"
            options={"require": ["exp", "iat", "sub"]},
        )
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        return None


def create_refresh_token(db: Session, user_id: uuid.UUID, settings: Settings) -> str:
    """Store a new refresh token and return it. Also deletes the user's expired ones."""
    now = datetime.now(UTC)
    db.execute(
        delete(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.expires_at <= now)
    )
    token = secrets.token_urlsafe(32)
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=_hash(token),
            expires_at=now + timedelta(minutes=settings.refresh_token_idle_minutes),
        )
    )
    return token


def use_refresh_token(db: Session, token: str) -> uuid.UUID | None:
    """Use up the token and return its user's id, or None if it's unknown or expired.

    A single DELETE, so if two requests send the same token, only one of them gets the id.
    """
    return db.scalar(
        delete(RefreshToken)
        .where(RefreshToken.token_hash == _hash(token), RefreshToken.expires_at > datetime.now(UTC))
        .returning(RefreshToken.user_id)
    )


def revoke_refresh_token(db: Session, token: str) -> None:
    db.execute(delete(RefreshToken).where(RefreshToken.token_hash == _hash(token)))


def _hash(token: str) -> str:
    # A fast hash is fine here, unlike for passwords: 256 random bits can't be guessed.
    return hashlib.sha256(token.encode()).hexdigest()
