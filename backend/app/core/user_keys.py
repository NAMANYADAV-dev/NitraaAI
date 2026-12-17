"""
user_keys.py  -  "bring your own key": a visitor's own API keys, for ONE request.

WHAT IT DOES:
    The website's Settings panel keeps a visitor's own keys in THEIR browser
    and sends them with each request in these headers:

        X-OpenAI-Key      "Ask AI where this is" (place guess)
        X-Gemini-Key      the phone jobs on every upload (phone facts, CVE summary)
        X-VirusTotal-Key  the VirusTotal hash check

    `UserKeyMiddleware` reads them, checks their shape, keeps them for this
    one request only (a ContextVar), and REMOVES the headers from the request,
    so no other part of the server (error logs included) can ever see them.

    The services then call `choose(provider, site_key)` with the site's own
    key from .env (read from their own settings): the answer is the visitor's
    key when they sent one, otherwise the site's key, otherwise None. The answer says WHOSE key
    it is, so an error can say "your key was refused" instead of blaming the
    site owner, and the site's shared daily budgets are not spent on calls
    the visitor pays for themselves.

SAFETY RULES:
    - Never stored, never logged, never cached: the ContextVar dies with the
      request. (Answers may be cached, e.g. a VirusTotal result for a hash:
      those are public facts, not the key.)
    - A key in the wrong shape is ignored as if not sent (never echoed back).
    - The owner's switches still win: if place detection or VirusTotal is
      switched off in .env, a visitor's key does not turn it on.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal

from starlette.types import ASGIApp, Receive, Scope, Send

Provider = Literal["openai", "gemini", "virustotal"]

# Header name (lower case, as ASGI gives it) -> provider.
HEADERS: dict[bytes, Provider] = {
    b"x-openai-key": "openai",
    b"x-gemini-key": "gemini",
    b"x-virustotal-key": "virustotal",
}

# Real keys: OpenAI "sk-proj-…" (letters, digits, - _), Gemini "AIza…" (39),
# VirusTotal 64 hex characters. Anything else is not a key we can use.
KEY_SHAPE = re.compile(r"[A-Za-z0-9._-]{16,256}")

_visitor_keys: ContextVar[dict[Provider, str] | None] = ContextVar("visitor_keys", default=None)


@dataclass(frozen=True)
class KeyChoice:
    key: str
    owner: Literal["visitor", "site"]

    @property
    def is_visitor(self) -> bool:
        return self.owner == "visitor"

    def __repr__(self) -> str:  # never print the key itself
        return f"KeyChoice(owner={self.owner!r}, key=<hidden>)"


def clean_key(value: str) -> str | None:
    """The key if it has a usable shape, else None."""
    value = value.strip()
    return value if KEY_SHAPE.fullmatch(value) else None


def read_headers(headers: list[tuple[bytes, bytes]]) -> tuple[dict[Provider, str], list[tuple[bytes, bytes]]]:
    """(the visitor's keys, the headers WITHOUT any key header)."""
    keys: dict[Provider, str] = {}
    kept: list[tuple[bytes, bytes]] = []
    for name, value in headers:
        provider = HEADERS.get(name.lower())
        if provider is None:
            kept.append((name, value))
            continue
        try:
            key = clean_key(value.decode("ascii"))
        except UnicodeDecodeError:
            key = None
        if key:
            keys[provider] = key
    return keys, kept


def visitor_key(provider: Provider) -> str | None:
    """The key the visitor sent with THIS request, if any."""
    keys = _visitor_keys.get()
    return keys.get(provider) if keys else None


def choose(provider: Provider, site_key: str) -> KeyChoice | None:
    """The visitor's own key for `provider` if they sent one, else the
    site's key (from .env), else None."""
    mine = visitor_key(provider)
    if mine:
        return KeyChoice(mine, "visitor")
    site_key = site_key.strip()
    return KeyChoice(site_key, "site") if site_key else None


class UserKeyMiddleware:
    """Pure ASGI middleware (not BaseHTTPMiddleware), so the ContextVar is
    set in the same task that runs the route, and reset afterwards."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        keys, kept = read_headers(list(scope.get("headers", [])))
        scope = {**scope, "headers": kept}          # the key headers are gone from here on
        token = _visitor_keys.set(keys or None)
        try:
            await self.app(scope, receive, send)
        finally:
            _visitor_keys.reset(token)
