"""
test_origins.py  -  tests for the ALLOWED_ORIGINS check (core/config.py).

WHAT IT CHECKS:
    1. Common slips are cleaned: spaces, a "/" at the end, capitals,
       the default port, the same address twice.
    2. Mistakes are refused with a clear message: "*", wildcards, page
       paths, missing https://, other schemes.
    3. On the live server (production): http://, localhost and an empty
       list are refused too - and loading the settings fails, so a wrong
       value stops the server at start-up.
    Run with:   uv run pytest
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, parse_origins

LIVE = "https://netra-ai.vercel.app"


def test_cleans_common_slips():
    text = " https://Netra-AI.vercel.app/ , https://netra-ai.vercel.app:443,http://localhost:3000 "
    assert parse_origins(text, production=False) == [LIVE, "http://localhost:3000"]


def test_keeps_a_real_port():
    assert parse_origins("https://staging.example.com:8443", production=True) == ["https://staging.example.com:8443"]


@pytest.mark.parametrize("bad", [
    "*",
    "https://*.vercel.app",
    "https://netra-ai.vercel.app/upload",          # a page, not a site
    "https://netra-ai.vercel.app?x=1",
    "netra-ai.vercel.app",                         # no https://
    "ftp://netra-ai.vercel.app",
    "javascript:alert(1)",
    "https://user:pass@netra-ai.vercel.app",
    "https://netra-ai.vercel.app:99999",
])
def test_refuses_mistakes_everywhere(bad):
    with pytest.raises(ValueError):
        parse_origins(bad, production=False)
    with pytest.raises(ValueError):
        parse_origins(bad, production=True)


@pytest.mark.parametrize("bad", [
    "http://netra-ai.vercel.app",
    "http://localhost:3000",
    "https://localhost:3000",
    "https://127.0.0.1",
    "https://app.localhost",
    "",
    " , ",
])
def test_refuses_on_the_live_server(bad):
    with pytest.raises(ValueError):
        parse_origins(bad, production=True)


def test_local_development_allows_localhost():
    assert parse_origins("http://localhost:3000", production=False) == ["http://localhost:3000"]


def test_wrong_value_stops_the_settings_loading():
    with pytest.raises(ValidationError, match="ALLOWED_ORIGINS"):
        Settings(app_env="production", allowed_origins="http://localhost:3000")
    with pytest.raises(ValidationError, match="wildcards"):
        Settings(allowed_origins="*")
    good = Settings(app_env="production", allowed_origins=f"{LIVE}/")
    assert good.origins_list == [LIVE]


def test_error_never_prints_secret_settings():
    with pytest.raises(ValidationError) as error:
        Settings(app_env="production", allowed_origins="*", gemini_api_key="SECRET-KEY-123")
    assert "SECRET-KEY-123" not in str(error.value)
    assert "wildcards" in str(error.value)
