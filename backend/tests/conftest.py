"""
conftest.py  -  shared helpers for ALL tests (pytest loads this file itself).

WHAT IT DOES:
    Defines "fixtures": small reusable pieces that tests can ask for just by
    naming them as a function argument, e.g.  def test_x(client, png_bytes):
"""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app


@pytest.fixture(autouse=True)  # autouse = runs before EVERY test automatically
def reset_rate_limiter():
    """Forget old request counts before each test.
    Without this, many tests in a row would hit the 20/minute rate limit
    (the test client always looks like the same IP address)."""
    app.state.limiter.reset()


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
