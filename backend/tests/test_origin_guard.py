"""
test_origin_guard.py  -  tests for the Origin guard (core/origin_guard.py).

WHAT IT CHECKS:
    1. On the real app: another website gets 403 on /api (also for the
       browser's OPTIONS pre-check), our own website and requests with no
       Origin pass, and /health is never checked.
    2. On a tiny stand-in app (so .env does not matter): the exact rules -
       listed origin passes, unknown and "null" are refused, capitals are
       fine, two Origin headers are refused, non-/api paths are not checked,
       and a refused request never reaches the app.
    Run with:   uv run pytest
"""

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.core.config import get_settings
from app.core.origin_guard import FORBIDDEN_MESSAGE, OriginGuardMiddleware

OURS = "https://netraai.example"


# ---- 1. The real app -----------------------------------------------------------

def test_other_website_is_refused_before_the_upload_is_read(client, png_bytes):
    reply = client.post(
        "/api/analyze",
        files={"file": ("x.png", png_bytes, "image/png")},
        headers={"Origin": "https://someone-else.example"},
    )
    assert reply.status_code == 403
    assert reply.json() == {"detail": FORBIDDEN_MESSAGE}


def test_other_website_pre_check_is_refused(client):
    reply = client.options(
        "/api/analyze",
        headers={"Origin": "https://someone-else.example", "Access-Control-Request-Method": "POST"},
    )
    assert reply.status_code == 403


def test_our_website_passes(client):
    ours = get_settings().origins_list[0]
    reply = client.get("/api/virustotal/available", headers={"Origin": ours})
    assert reply.status_code == 200
    assert reply.headers.get("access-control-allow-origin") == ours


def test_no_origin_passes(client):
    assert client.get("/api/virustotal/available").status_code == 200


def test_health_is_never_checked(client):
    assert client.get("/health", headers={"Origin": "https://someone-else.example"}).status_code == 200


# ---- 2. The rules, on a stand-in app ----------------------------------------------

@pytest.fixture
def guarded():
    """A tiny app behind the guard that counts how often it was reached."""
    reached = {"count": 0}

    async def endpoint(_request):
        reached["count"] += 1
        return JSONResponse({"ok": True})

    app = Starlette(routes=[Route("/api/thing", endpoint), Route("/other", endpoint)])
    return TestClient(OriginGuardMiddleware(app, allowed_origins=[OURS])), reached


@pytest.mark.parametrize("origin", [OURS, "HTTPS://NetraAI.example"])
def test_listed_origin_passes(guarded, origin):
    client, reached = guarded
    assert client.get("/api/thing", headers={"Origin": origin}).status_code == 200
    assert reached["count"] == 1


@pytest.mark.parametrize("origin", [
    "https://someone-else.example",
    "http://netraai.example",            # http instead of https
    "https://netraai.example.evil.com",  # looks alike, is not
    "null",                              # sandboxed frame or local file
    "",
])
def test_unknown_origin_is_refused_and_never_reaches_the_app(guarded, origin):
    client, reached = guarded
    reply = client.get("/api/thing", headers={"Origin": origin})
    assert reply.status_code == 403
    assert reply.headers["cache-control"] == "no-store"
    assert reached["count"] == 0


def test_two_origin_headers_are_refused(guarded):
    client, reached = guarded
    reply = client.get("/api/thing", headers=[("Origin", OURS), ("Origin", "https://someone-else.example")])
    assert reply.status_code == 403
    assert reached["count"] == 0


def test_paths_outside_api_are_not_checked(guarded):
    client, reached = guarded
    assert client.get("/other", headers={"Origin": "https://someone-else.example"}).status_code == 200
    assert reached["count"] == 1
