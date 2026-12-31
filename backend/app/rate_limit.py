"""Rate limits for endpoints that are expensive or guessable (#42).

Register and login hash or check a password with Argon2id, about 50-100 ms of CPU in the
threadpool the whole app shares, and anyone can call them without logging in. Limiting them
before the password is touched keeps one client from slowing down everyone else, and the
per-email login limit slows down guessing one account's password.

The tradeoff of the per-email limit: anyone who knows an email can keep that account from
logging in by sending 10 wrong passwords every 15 minutes. #42 asks for the limit, and slowing
down password guessing is worth more here than that nuisance.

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

    def hit(self, *checks: tuple[str, Limit]) -> int | None:
        """Count a request against each (key, limit), all or nothing.

        Returns None if every limit allows it, and records it under every key. Otherwise
        records nothing and returns the seconds until all of them will allow it. So a request
        refused by one limit doesn't use up another, a client that keeps retrying isn't locked
        out for longer than the window, and refused requests add no keys to memory.
        """
        with self._lock:
            now = self._clock()
            self._sweep(now)
            waits = []
            for key, limit in checks:
                hits = self._hits.get(key)
                if not hits:
                    continue
                while hits and hits[0] <= now - limit.seconds:
                    hits.popleft()
                if len(hits) >= limit.requests:
                    waits.append(max(1, math.ceil(hits[0] + limit.seconds - now)))
            if waits:
                return max(waits)
            for key, limit in checks:
                self._hits.setdefault(key, deque()).append(now)
                self._windows[key] = limit.seconds
            return None

    def _sweep(self, now: float) -> None:
        self._since_sweep += 1
        if self._since_sweep < _SWEEP_EVERY:
            return
        self._since_sweep = 0
        expired = [
            key
            for key, hits in self._hits.items()
            if not hits or hits[-1] <= now - self._windows[key]
        ]
        for key in expired:
            del self._hits[key], self._windows[key]


def enforce(request: Request, *checks: tuple[str, Limit]) -> None:
    """Count the request against each (key, limit), and answer 429 if any is used up.

    `Retry-After` is the longest wait among the limits that refused, so a retry then succeeds.
    """
    limiter: RateLimiter = request.app.state.rate_limiter
    wait = limiter.hit(*checks)
    if wait is not None:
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
