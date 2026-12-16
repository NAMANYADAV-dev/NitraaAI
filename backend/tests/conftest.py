"""
conftest.py  -  shared helpers for ALL tests (pytest loads this file itself).

WHAT IT DOES:
    Defines "fixtures": small reusable pieces that tests can ask for just by
    naming them as a function argument, e.g.  def test_x(client, png_bytes):
"""

import io

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.routes import place_guess
from app.main import app
from app.services.device import phone_lookup
from app.services.location import gemini, nominatim, ocr, place_photos


@pytest.fixture(autouse=True)  # autouse = runs before EVERY test automatically
def reset_rate_limiter():
    """Forget old request counts before each test.
    Without this, many tests in a row would hit the 20/minute rate limit
    (the test client always looks like the same IP address)."""
    app.state.limiter.reset()
    place_guess.visitor_limiter.reset()       # the AI place guess has its own limits
    place_guess.site_limiter.reset()


@pytest.fixture(autouse=True)
def no_internet_address_lookup(monkeypatch):
    """No test may reach the real OpenStreetMap. Any upload with GPS now
    looks up an address, so the lookup is pointed at a fake server that
    answers "503 unavailable" - unless a test puts its own fake server in
    `nominatim._transport`. Also: an empty cache, and no 1.1 s spacing."""
    nominatim.clear_cache()
    monkeypatch.setattr(nominatim, "MIN_GAP_S", 0.0)
    monkeypatch.setattr(nominatim, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
    yield
    nominatim.clear_cache()


@pytest.fixture(autouse=True)
def no_openai_key_from_env_file(monkeypatch):
    """Tests build Settings() that read backend/.env: an empty OPENAI_API_KEY
    in the environment wins over it, so the owner's real key never switches
    a test to OpenAI. Tests about OpenAI pass their own fake key."""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    # The settings are kept once loaded (maybe before the line above ran):
    # the OpenAI module gets its own settings with no key.
    from app.core.config import Settings
    from app.services import openai_chat

    no_key = Settings(openai_api_key="")
    monkeypatch.setattr(openai_chat, "get_settings", lambda: no_key)


@pytest.fixture(autouse=True)
def no_internet_gemini(monkeypatch):
    """No test may reach the real Gemini, even with a real key in
    backend/.env: without a client, calls go to a fake server that answers
    "503 unavailable", unless a test puts its own fake in `gemini._transport`."""
    monkeypatch.setattr(gemini, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))


@pytest.fixture(autouse=True)
def no_internet_device_lookup(monkeypatch):
    """The phone/camera lookup runs with every analysis that names a camera
    model. No test may reach the real Gemini with it either: calls go to a
    fake that answers 503, and the kept answers and daily count start empty."""
    phone_lookup.clear_cache()
    monkeypatch.setattr(phone_lookup, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
    yield
    phone_lookup.clear_cache()


@pytest.fixture(autouse=True)
def no_internet_vuln_explain(monkeypatch):
    """The old-phone bug explanation runs automatically too. No test may
    reach the real Gemini with it: calls go to a fake that answers 503, and
    the kept answers and daily count start empty."""
    from app.services.device import vuln_explain

    vuln_explain.clear_cache()
    monkeypatch.setattr(vuln_explain, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
    yield
    vuln_explain.clear_cache()


@pytest.fixture(autouse=True)
def no_internet_place_photos(monkeypatch):
    """No test may reach the real Wikimedia Commons: calls go to a fake that
    answers 503, and kept answers start empty."""
    from app.api.routes import place_photos as place_photos_route

    place_photos.clear_cache()
    place_photos_route.visitor_limiter.reset()
    monkeypatch.setattr(place_photos, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
    yield
    place_photos.clear_cache()
    place_photos_route.visitor_limiter.reset()


@pytest.fixture(autouse=True)
def no_internet_wikipedia(monkeypatch):
    """No test may reach the real Wikipedia: calls get 503, kept answers start empty."""
    from app.api.routes import place_summary as place_summary_route
    from app.services.location import wikipedia

    wikipedia.clear_cache()
    place_summary_route.visitor_limiter.reset()
    monkeypatch.setattr(wikipedia, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
    yield
    wikipedia.clear_cache()
    place_summary_route.visitor_limiter.reset()


@pytest.fixture(autouse=True)
def no_internet_virustotal(monkeypatch):
    """No test may reach the real VirusTotal, even with a real key in
    backend/.env: calls go to a fake that answers 503, unless a test puts
    its own fake in `virustotal._transport`. Kept answers and the route's
    limits start empty."""
    from app.api.routes import virustotal as route
    from app.services.security import virustotal

    virustotal.clear_cache()
    monkeypatch.setattr(virustotal, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
    for limiter in (route.visitor_limiter, route.site_minute_limiter, route.site_daily_limiter):
        limiter.reset()
    yield
    virustotal.clear_cache()


@pytest.fixture(autouse=True)
def no_internet_device_facts(monkeypatch):
    """No test may reach the real endoflife.date or NVD: calls go to a fake
    that answers 503, unless a test puts its own fake in `eol._transport` /
    `cves._transport`. Both read the DEFAULT settings (not backend/.env), so
    the owner's real NVD_API_KEY is never used or sent by a test. Kept
    answers and NVD's request count start empty."""
    from app.core.config import Settings
    from app.services.device import cves, eol

    defaults = Settings(_env_file=None)
    for module in (eol, cves):
        module.clear_cache()
        monkeypatch.setattr(module, "_transport", httpx.MockTransport(lambda _request: httpx.Response(503)))
        monkeypatch.setattr(module, "get_settings", lambda: defaults)
    yield
    eol.clear_cache()
    cves.clear_cache()


@pytest.fixture(autouse=True)
def no_real_ocr(monkeypatch):
    """Every upload now runs OCR. If Tesseract is installed on this PC, each
    API test would spend seconds reading text, and results would depend on
    the PC. So by default OCR acts "not installed"; tests in test_ocr.py
    plug in a fake Tesseract, or the real one on purpose."""
    monkeypatch.setattr(ocr, "_find_tesseract", lambda: None)


@pytest.fixture
def client() -> TestClient:
    """A fake browser that can call our API without starting a real server."""
    return TestClient(app)


def _make_image(fmt: str, size=(64, 48)) -> bytes:
    """Draw a tiny solid-colour image in memory and return its file bytes."""
    buffer = io.BytesIO()
    Image.new("RGB", size, "blue").save(buffer, fmt)
    return buffer.getvalue()


@pytest.fixture
def png_bytes() -> bytes:
    return _make_image("PNG")


@pytest.fixture
def jpeg_bytes() -> bytes:
    return _make_image("JPEG")
