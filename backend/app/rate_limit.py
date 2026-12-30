"""Rate limits for endpoints that are expensive or guessable (#42).

Register and login hash or check a password with Argon2id, about 50-100 ms of CPU in the
threadpool the whole app shares, and anyone can call them without logging in. Limiting them
before the password is touched keeps one client from slowing down everyone else, and the
per-email login limit slows down guessing one account's password.

The counts live in memory, in one `RateLimiter` per app. That is right for the single Uvicorn
process the backend runs today. Running several processes or servers would need a shared store
such as Redis, or each one would allow the full limit.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request

from app.errors import ApiError


@dataclass(frozen=True)
class Limit:
    requests: int
    seconds: int


# Loose enough for a class registering from one campus network, which shares an IP.
REGISTER_PER_IP = Limit(20, 60 * 60)
LOGIN_PER_IP = Limit(30, 5 * 60)
LOGIN_PER_EMAIL = Limit(10, 15 * 60)

# Every this many hits, forget keys whose requests have all expired, so memory stays bounded.
_SWEEP_EVERY = 1000


class RateLimiter:
    """Sliding-window limiter: at most `limit.requests` hits per key in any `limit.seconds`."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._windows: dict[str, int] = {}
        self._lock = threading.Lock()  # sync endpoints run on several threads at once
        self._since_sweep = 0

    def hit(self, key: str, limit: Limit) -> int | None:
        """Count a request. Returns None if it's allowed, or the seconds until one will be.

        A refused request isn't counted, so a client that keeps retrying isn't locked out for
        longer than the window.
        """
        with self._lock:
            now = self._clock()
            self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            self._windows[key] = limit.seconds
            while hits and hits[0] <= now - limit.seconds:
                hits.popleft()
            if len(hits) >= limit.requests:
                return max(1, math.ceil(hits[0] + limit.seconds - now))
            hits.append(now)
            return None

    def _sweep(self, now: float) -> None:
        self._since_sweep += 1
        if self._since_sweep < _SWEEP_EVERY:
            return
        self._since_sweep = 0
        for key in [k for k, hits in self._hits.items() if hits[-1] <= now - self._windows[k]]:
            del self._hits[key], self._windows[key]


def enforce(request: Request, *checks: tuple[str, Limit]) -> None:
    """Count the request against each (key, limit), and answer 429 if any is used up.

    Each limit is checked on its own, so `Retry-After` is the longest wait among those that
    refused, and the client won't be refused again when it retries then.
    """
    limiter: RateLimiter = request.app.state.rate_limiter
    waits = [wait for key, limit in checks if (wait := limiter.hit(key, limit)) is not None]
    if waits:
        wait = max(waits)
        raise ApiError(
            429,
            "rate_limited",
            f"Too many requests. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )


def client_ip(request: Request) -> str:
    """The caller's address. Behind a reverse proxy, Uvicorn must be started with
    `--proxy-headers` and `--forwarded-allow-ips` set to the proxy, or every request would
    seem to come from the proxy and share one limit."""
    return request.client.host if request.client else "unknown"
