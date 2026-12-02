"""The shared error format, used by every endpoint except `/health`.

    {"error": {"code": "not_found", "message": "Note not found.", "details": [...]}}

See `docs/api/openapi.yaml` (the `Error` schema) and `docs/api/README.md` (the Errors table).
Raise `ApiError` from route code; the handlers below turn it, FastAPI's validation errors and
Starlette's own HTTP errors (unknown path, wrong method) into this format.
"""

import logging
from http import HTTPStatus
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

ErrorCode = Literal[
    "validation_error",
    "unauthorized",
    "invalid_credentials",
    "not_found",
    "method_not_allowed",
    "conflict",
    "rate_limited",
    "llm_unavailable",
    "internal_error",
]

INTERNAL_ERROR_MESSAGE = "Something went wrong. Please try again."

# Code and default message for HTTP errors raised by the framework rather than by our code.
_DEFAULTS: dict[int, tuple[ErrorCode, str]] = {
    400: ("validation_error", "The request is invalid."),
    401: ("unauthorized", "You need to log in."),
    404: ("not_found", "Not found."),
    405: ("method_not_allowed", "This method isn't allowed here."),
    409: ("conflict", "The request clashes with the current state."),
    422: ("validation_error", "The request is invalid."),
    429: ("rate_limited", "Too many requests. Please try again later."),
}


class ApiError(Exception):
    """An expected error, returned to the client in the shared format.

    raise ApiError(404, "not_found", "Note not found.")
    raise ApiError(429, "rate_limited", "Too many attempts.", headers={"Retry-After": "30"})
    """

    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


def error_response(
    status_code: int,
    code: ErrorCode,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse({"error": error}, status_code=status_code, headers=headers)


async def _handle_api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(exc.status_code, exc.code, exc.message, headers=exc.headers)


async def _handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Only the location and message: the rejected input could be a password.
    details = [
        {"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]}
        for error in exc.errors()
    ]
    return error_response(422, "validation_error", "The request is invalid.", details=details)


async def _handle_http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    status = exc.status_code
    if status in _DEFAULTS:
        code, message = _DEFAULTS[status]
    elif status >= 500:
        code, message = "internal_error", INTERNAL_ERROR_MESSAGE
    else:
        code, message = "validation_error", "The request is invalid."
    # Keep a custom detail, but not Starlette's default one ("Not Found").
    if isinstance(exc.detail, str) and exc.detail != HTTPStatus(status).phrase and status < 500:
        message = exc.detail
    return error_response(status, code, message, headers=exc.headers)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_error)


class UnhandledErrorMiddleware:
    """Turn any unexpected exception into a 500 `internal_error`, and log it.

    This is a middleware rather than `@app.exception_handler(Exception)` so that it can sit
    inside `CORSMiddleware`. An `Exception` handler runs in Starlette's outermost
    `ServerErrorMiddleware`, so its response would have no CORS headers and the browser would
    hide it from the client. Add this middleware before `CORSMiddleware`.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def send_and_track(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_and_track)
        except Exception:
            logger.exception("Unhandled error on %s %s", scope["method"], scope["path"])
            if response_started:
                raise  # too late to send a different response
            response = error_response(500, "internal_error", INTERNAL_ERROR_MESSAGE)
            await response(scope, receive, send)
