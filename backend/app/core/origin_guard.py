"""
origin_guard.py  -  only OUR website may use the API from a browser.

WHAT IT DOES:
    A small layer (ASGI middleware) in front of every /api/... path. It reads
    the request's `Origin` header (the address of the website whose page made
    the request) and:

        Origin in ALLOWED_ORIGINS       ->  passes on
        Origin present but not listed   ->  403 "not allowed", nothing runs
        no Origin at all                ->  passes on (see below)

WHY (CORS IS NOT ENOUGH ON SOME HOSTS):
    CORS (main.py) only TELLS the browser which website may read our answers.
    Hugging Face Spaces' proxy adds its own CORS headers that allow every
    website, so another site's page could call our API and spend our limits
    (AI, VirusTotal, NVD). This check runs inside our own server, after the
    proxy, so no proxy can change it.

WHO IS STOPPED, WHO IS NOT:
    - Another website in a browser: stopped. Browsers always send Origin on
      such requests, and a page cannot change it.
    - Our website: allowed (and localhost while developing).
    - Requests with no Origin: allowed. That is the host's health check,
      a person opening /health, curl or a script. A script could also send
      a fake Origin; no header check can stop that, which is why the rate
      limits (rate_limit.py) and the daily caps stay in place for everyone.
    - Origin "null" (sandboxed frames, local files): stopped.

    /health is outside /api, so it is never checked.
"""

import json

from starlette.types import ASGIApp, Receive, Scope, Send

#: Paths this guard protects. Everything a website calls lives under /api.
GUARDED_PREFIX = "/api/"

FORBIDDEN_MESSAGE = "This website is not allowed to use the NetraAI API."


class OriginGuardMiddleware:
    """Answers 403 to /api requests from a website not in ALLOWED_ORIGINS."""

    def __init__(self, app: ASGIApp, allowed_origins: list[str]) -> None:
        self.app = app
        # parse_origins() (config.py) already gave clean, lower-case
        # addresses without a "/" or a default port, the way browsers send them.
        self.allowed = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(GUARDED_PREFIX):
            await self.app(scope, receive, send)
            return

        origins = [value for name, value in scope["headers"] if name == b"origin"]
        if not origins:
            await self.app(scope, receive, send)
            return

        # Exactly one Origin, and it must be on the list. Two Origin headers
        # never come from a browser: refuse rather than guess which counts.
        origin = origins[0].decode("latin-1").strip().lower() if len(origins) == 1 else ""
        if origin in self.allowed:
            await self.app(scope, receive, send)
            return

        body = json.dumps({"detail": FORBIDDEN_MESSAGE}).encode()
        await send({
            "type": "http.response.start",
            "status": 403,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
            ],
        })
        await send({"type": "http.response.body", "body": body})
