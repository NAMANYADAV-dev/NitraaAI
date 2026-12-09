"""
rate_limit.py  -  "max 20 requests per minute per visitor", checked FIRST.

WHAT IT DOES:
    A small layer (ASGI middleware) in front of the whole API. For every
    request it asks "has this visitor used up their limit?" and, if so,
    answers 429 Too Many Requests at once - before the upload is even read,
    so a flood of big uploads costs almost nothing.

    The visitor is told apart by core/client_ip.py (real IP behind the
    host's proxy, cannot be faked). The limit is RATE_LIMIT in .env.

WHY NOT slowapi (used before):
    slowapi looks up which route a request is for, and newer FastAPI hides
    routes added with include_router() inside an object slowapi does not
    understand. It then found NO route, treated every /api request as
    "exempt", and never limited anything. This layer does not look at
    routes at all: it limits every path except the few listed as free, so a
    FastAPI update cannot switch it off silently. (The tests check it.)

NOT LIMITED:
    - /health         hosting dashboards ping it often
    - OPTIONS         the browser's CORS pre-check before a real request;
                      the real request that follows is counted
    - non-HTTP        (websockets; we have none)

LIMITS:
    Counts live in this process's memory (moving window from the `limits`
    library): fine for one server process, which is how the Dockerfile runs
    it. Several processes or servers would need a shared store (Redis).
"""

import json
import time
from collections.abc import Callable

from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

FREE_PATHS = frozenset({"/health"})


class RateLimiter:
    """The counts. One shared object, so tests can reset it."""

    def __init__(self, limit: str, key_func: Callable[[Request], str]) -> None:
        self.item = parse(limit)              # e.g. "20/minute" -> 20 per 60 s
        self.key_func = key_func
        self.storage = MemoryStorage()
        self.strategy = MovingWindowRateLimiter(self.storage)

    def allow(self, request: Request) -> tuple[bool, int]:
        """(allowed?, seconds until a request is allowed again)."""
        key = self.key_func(request)
        if self.strategy.hit(self.item, key):
            return True, 0
        reset_at = self.strategy.get_window_stats(self.item, key).reset_time
        return False, max(1, int(reset_at - time.time()) + 1)

    def reset(self) -> None:
        """Forget every count (tests)."""
        self.storage.reset()


class RateLimitMiddleware:
    """Answers 429 when the visitor is over the limit; otherwise passes on."""

    def __init__(self, app: ASGIApp, limiter: RateLimiter) -> None:
        self.app = app
        self.limiter = limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] == "OPTIONS" or scope["path"] in FREE_PATHS:
            await self.app(scope, receive, send)
            return

        allowed, retry_after = self.limiter.allow(Request(scope))
        if allowed:
            await self.app(scope, receive, send)
            return

        body = json.dumps({"detail": "Too many requests. Please wait a minute and try again."}).encode()
        await send({
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"retry-after", str(retry_after).encode()),
            ],
        })
        await send({"type": "http.response.body", "body": body})
