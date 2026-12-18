"""
test_user_keys.py  -  "bring your own key" (core/user_keys.py, the services
that use it, and api/routes/keys.py). Every outside service is FAKED.

WHAT IT CHECKS:
    1. Reading: the three headers are read, a key in the wrong shape is
       ignored, and the key headers are REMOVED from the request.
    2. Choosing: the visitor's key wins over the site's; no visitor key =
       the site's; neither = None. The key lives for one request only and
       never shows in repr().
    3. Owner's switches: a visitor key does NOT turn on a feature the owner
       switched off.
    4. VirusTotal: the visitor's key is the one sent; "your key" messages;
       the site's daily budget is not used.
    5. Place guess: the visitor's OpenAI key is sent; "your key" messages;
       the site's daily budget is not used.
    6. Gemini phone jobs use the visitor's Gemini key.
    7. Test key: only the visitor's key is tested (never the site's); each
       answer; the key never in a URL or in an answer; the limit.
    8. CORS lets the browser send the three headers.
    Run with:   uv run pytest
"""

import asyncio
import hashlib

import httpx
import pytest
from pydantic import SecretStr

from app.api.routes import keys as keys_route
from app.api.routes import place_guess
from app.api.routes import virustotal as vt_route
from app.core import user_keys
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimiter
from app.core.user_keys import UserKeyMiddleware, choose, read_headers, visitor_key
from app.services import openai_chat
from app.services.location import gemini
from app.services.security import virustotal

OPENAI_MINE = "sk-proj-visitor-own-key-0000"
OPENAI_SITE = "sk-proj-site-owner-key-1111"
GEMINI_MINE = "AIzaVisitorOwnKey00000000000000000000"
VT_MINE = "a" * 64
VT_SITE = "b" * 64
SHA = hashlib.sha256(b"a photo").hexdigest()

MINE = {"X-OpenAI-Key": OPENAI_MINE, "X-Gemini-Key": GEMINI_MINE, "X-VirusTotal-Key": VT_MINE}


def run_with_keys(headers: list[tuple[bytes, bytes]], inside):
    """Run `inside()` as a route would, behind UserKeyMiddleware."""
    seen = {}

    async def app(scope, _receive, _send):
        seen["headers"] = scope["headers"]
        seen["value"] = inside()

    asyncio.run(UserKeyMiddleware(app)({"type": "http", "headers": headers}, None, None))
    return seen


# ------------------------------------------------------------ 1. reading --
def test_reads_all_three_headers_in_any_case():
    keys, kept = read_headers([
        (b"X-OpenAI-Key", OPENAI_MINE.encode()),
        (b"x-gemini-key", GEMINI_MINE.encode()),
        (b"X-VIRUSTOTAL-KEY", VT_MINE.encode()),
        (b"content-type", b"application/json"),
    ])
    assert keys == {"openai": OPENAI_MINE, "gemini": GEMINI_MINE, "virustotal": VT_MINE}
    assert kept == [(b"content-type", b"application/json")]


@pytest.mark.parametrize("value", [b"", b"short", b"has space in it 1234", b"semi;colon-0123456789",
                                   "ключ-0123456789abcdef".encode(), b"\xff\xfe-not-ascii-0123456789", b"x" * 300])
def test_a_key_in_the_wrong_shape_is_ignored_and_still_removed(value):
    keys, kept = read_headers([(b"x-openai-key", value)])
    assert keys == {} and kept == []


def test_spaces_around_a_key_are_trimmed():
    keys, _ = read_headers([(b"x-openai-key", f"  {OPENAI_MINE}  ".encode())])
    assert keys == {"openai": OPENAI_MINE}


def test_key_headers_are_gone_inside_the_request():
    seen = run_with_keys([(b"x-openai-key", OPENAI_MINE.encode()), (b"accept", b"*/*")],
                         lambda: visitor_key("openai"))
    assert seen["value"] == OPENAI_MINE
    assert seen["headers"] == [(b"accept", b"*/*")]


def test_key_does_not_outlive_the_request():
    run_with_keys([(b"x-openai-key", OPENAI_MINE.encode())], lambda: None)
    assert visitor_key("openai") is None


# ----------------------------------------------------------- 2. choosing --
def test_visitor_key_wins_over_the_site_key():
    seen = run_with_keys([(b"x-openai-key", OPENAI_MINE.encode())], lambda: choose("openai", OPENAI_SITE))
    assert seen["value"].key == OPENAI_MINE and seen["value"].is_visitor


def test_site_key_without_a_visitor_key():
    chosen = choose("openai", f" {OPENAI_SITE} ")
    assert chosen.key == OPENAI_SITE and chosen.owner == "site"


def test_no_key_at_all():
    assert choose("openai", "  ") is None


def test_a_key_for_one_service_is_not_used_for_another():
    seen = run_with_keys([(b"x-openai-key", OPENAI_MINE.encode())], lambda: choose("gemini", ""))
    assert seen["value"] is None


def test_repr_never_shows_the_key():
    chosen = choose("openai", OPENAI_SITE)
    assert OPENAI_SITE not in repr(chosen) and "hidden" in repr(chosen)


# ------------------------------------------------- 3. owner's switches win --
def test_visitor_key_does_not_switch_on_virustotal(client, monkeypatch):
    settings = get_settings().model_copy(update={"virustotal_enabled": False, "virustotal_api_key": SecretStr("")})
    monkeypatch.setattr(virustotal, "get_settings", lambda: settings)
    assert client.get("/api/virustotal/available", headers=MINE).json() == {"available": False}


def test_visitor_key_does_not_switch_on_the_place_guess(client, monkeypatch):
    settings = Settings(openai_api_key="", place_detection_enabled=False)
    for module in (gemini, openai_chat):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    assert client.get("/api/place-guess/available", headers=MINE).json()["available"] is False


# -------------------------------------------------------------- 4. VirusTotal --
@pytest.fixture
def vt(monkeypatch):
    """VirusTotal with the SITE's (fake) key and fresh limits; returns the
    requests a fake VirusTotal received."""
    settings = get_settings().model_copy(update={"virustotal_enabled": True, "virustotal_api_key": SecretStr(VT_SITE)})
    monkeypatch.setattr(virustotal, "get_settings", lambda: settings)
    virustotal.clear_cache()
    for name, limit in (("visitor_limiter", "100/minute"), ("site_minute_limiter", "100/minute"),
                        ("site_daily_limiter", "100/day")):
        monkeypatch.setattr(vt_route, name, RateLimiter(limit, vt_route.client_key))
    seen: list[httpx.Request] = []
    status = {"code": 404}

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status["code"])

    monkeypatch.setattr(virustotal, "_transport", httpx.MockTransport(answer))
    yield seen, status
    virustotal.clear_cache()


def test_virustotal_sends_the_visitors_key(client, vt):
    seen, _ = vt
    assert client.post("/api/virustotal", json={"sha256": SHA}, headers=MINE).json()["status"] == "not_found"
    assert seen[0].headers["x-apikey"] == VT_MINE


def test_virustotal_sends_the_site_key_without_one(client, vt):
    seen, _ = vt
    client.post("/api/virustotal", json={"sha256": SHA})
    assert seen[0].headers["x-apikey"] == VT_SITE


@pytest.mark.parametrize(("code", "status", "words"), [(401, "bad_key", "your own key"),
                                                       (429, "limit", "Your own VirusTotal key")])
def test_virustotal_blames_the_visitors_own_key(client, vt, code, status, words):
    _, answer = vt
    answer["code"] = code
    body = client.post("/api/virustotal", json={"sha256": SHA}, headers=MINE).json()
    assert body["status"] == status and words in body["message"] and VT_MINE not in body["message"]


def test_virustotal_site_budget_not_used_with_own_key(client, vt, monkeypatch):
    monkeypatch.setattr(vt_route, "site_daily_limiter", RateLimiter("1/day", lambda _r: "whole-site"))
    for n in range(3):
        sha = hashlib.sha256(str(n).encode()).hexdigest()
        assert client.post("/api/virustotal", json={"sha256": sha}, headers=MINE).status_code == 200
    # The site's one daily check is still there for visitors without a key.
    assert client.post("/api/virustotal", json={"sha256": SHA}).status_code == 200
    assert client.post("/api/virustotal", json={"sha256": "c" * 64}).status_code == 429


# ----------------------------------------------------------- 5. place guess --
@pytest.fixture
def ai(monkeypatch):
    """Place detection on, with the SITE's (fake) OpenAI key; a fake OpenAI."""
    settings = Settings(openai_api_key=OPENAI_SITE, openai_model="gpt-5.6-luna", place_detection_enabled=True)
    for module in (gemini, openai_chat):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    seen: list[httpx.Request] = []
    status = {"code": 500}

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status["code"], json={"error": {"message": "nope"}})

    monkeypatch.setattr(gemini, "_transport", httpx.MockTransport(answer))
    return seen, status


def guess(client, jpeg, headers=None):
    return client.post("/api/place-guess", files={"file": ("p.jpg", jpeg, "image/jpeg")}, headers=headers or {})


def test_place_guess_available_with_only_a_visitor_key(client, monkeypatch):
    settings = Settings(openai_api_key="", place_detection_enabled=True)
    for module in (gemini, openai_chat):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    assert client.get("/api/place-guess/available").json()["available"] is False
    assert client.get("/api/place-guess/available", headers=MINE).json() == {"available": True, "provider": "openai"}


def test_place_guess_sends_the_visitors_key(client, ai, jpeg_bytes):
    seen, _ = ai
    guess(client, jpeg_bytes, MINE)
    assert seen[0].headers["authorization"] == f"Bearer {OPENAI_MINE}"


def test_place_guess_sends_the_site_key_without_one(client, ai, jpeg_bytes):
    seen, _ = ai
    guess(client, jpeg_bytes)
    assert seen[0].headers["authorization"] == f"Bearer {OPENAI_SITE}"


@pytest.mark.parametrize(("code", "words"), [(401, "refused your own key"), (429, "Your own OpenAI key")])
def test_place_guess_blames_the_visitors_own_key(client, ai, jpeg_bytes, code, words):
    _, answer = ai
    answer["code"] = code
    body = guess(client, jpeg_bytes, MINE).json()
    assert words in body["reason"] and OPENAI_MINE not in str(body)


def test_place_guess_site_key_errors_do_not_say_your_key(client, ai, jpeg_bytes):
    _, answer = ai
    answer["code"] = 401
    assert "your own" not in guess(client, jpeg_bytes).json()["reason"]


def test_place_guess_site_budget_not_used_with_own_key(client, ai, jpeg_bytes, monkeypatch):
    monkeypatch.setattr(place_guess, "site_limiter", RateLimiter("1/day", lambda _r: "whole-site"))
    for _ in range(3):
        assert guess(client, jpeg_bytes, MINE).status_code == 200
    assert guess(client, jpeg_bytes).status_code == 200      # the site's one guess is still there
    assert guess(client, jpeg_bytes).status_code == 429


# -------------------------------------------------------- 6. Gemini phone jobs --
def test_gemini_phone_jobs_use_the_visitors_key(monkeypatch):
    settings = Settings(gemini_api_key="AIzaSiteOwnerKey111111111111111111111", place_detection_enabled=True)
    monkeypatch.setattr(gemini, "get_settings", lambda: settings)
    seen = run_with_keys([(b"x-gemini-key", GEMINI_MINE.encode())], gemini._setup)
    assert seen["value"][0] == GEMINI_MINE
    assert gemini._setup()[0] == "AIzaSiteOwnerKey111111111111111111111"


# ------------------------------------------------------------- 7. Test key --
@pytest.fixture
def tester(monkeypatch):
    """A fake for every service; returns (requests seen, status to answer)."""
    monkeypatch.setattr(keys_route, "visitor_limiter", RateLimiter("100/minute", keys_route.client_key))
    seen: list[httpx.Request] = []
    status = {"code": 200}

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status["code"], json={"error": {"message": f"bad key {OPENAI_MINE}"}})

    monkeypatch.setattr(keys_route, "_transport", httpx.MockTransport(answer))
    return seen, status


def test_key(client, provider, headers=None):
    return client.post("/api/keys/test", json={"provider": provider}, headers=headers or {})


test_key.__test__ = False        # a helper, not a test


@pytest.mark.parametrize(("provider", "header", "key", "host"), [
    ("openai", "authorization", f"Bearer {OPENAI_MINE}", "api.openai.com"),
    ("gemini", "x-goog-api-key", GEMINI_MINE, "generativelanguage.googleapis.com"),
    ("virustotal", "x-apikey", VT_MINE, "www.virustotal.com"),
])
def test_test_key_ok_sends_the_key_only_in_a_header(client, tester, provider, header, key, host):
    seen, _ = tester
    body = test_key(client, provider, MINE).json()
    assert body["status"] == "ok"
    assert seen[0].url.host == host and seen[0].headers[header] == key
    assert key.removeprefix("Bearer ") not in str(seen[0].url)


def test_test_key_without_a_visitor_key_never_uses_the_site_key(client, tester, monkeypatch):
    seen, _ = tester
    settings = get_settings().model_copy(update={"virustotal_api_key": SecretStr(VT_SITE)})
    monkeypatch.setattr(virustotal, "get_settings", lambda: settings)
    assert test_key(client, "virustotal").json()["status"] == "missing"
    assert seen == []


@pytest.mark.parametrize(("provider", "code", "status"), [
    ("openai", 401, "refused"), ("gemini", 400, "refused"), ("gemini", 403, "refused"),
    ("virustotal", 401, "refused"), ("virustotal", 404, "ok"), ("openai", 429, "limit"), ("openai", 500, "unavailable"),
])
def test_test_key_answers(client, tester, provider, code, status):
    _, answer = tester
    answer["code"] = code
    body = test_key(client, provider, MINE).json()
    assert body["status"] == status
    assert OPENAI_MINE not in body["message"]         # the service's own text is never passed on


def test_openai_ok_says_credit_is_not_checked(client, tester):
    assert "credit" in test_key(client, "openai", MINE).json()["message"]


def test_test_key_network_down(client, monkeypatch):
    def down(_request):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(keys_route, "_transport", httpx.MockTransport(down))
    assert test_key(client, "gemini", MINE).json()["status"] == "unavailable"


def test_test_key_limit(client, tester, monkeypatch):
    monkeypatch.setattr(keys_route, "visitor_limiter", RateLimiter("2/minute", keys_route.client_key))
    assert test_key(client, "openai", MINE).status_code == 200
    assert test_key(client, "openai", MINE).status_code == 200
    response = test_key(client, "openai", MINE)
    assert response.status_code == 429 and "Retry-After" in response.headers


def test_test_key_unknown_provider_is_refused(client, tester):
    assert test_key(client, "anthropic", MINE).status_code == 422


# ------------------------------------------------------------------ 8. CORS --
def test_browser_may_send_the_key_headers(client):
    allowed = get_settings().origins_list[0]
    response = client.options("/api/keys/test", headers={
        "Origin": allowed, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-openai-key,x-gemini-key,x-virustotal-key",
    })
    assert response.status_code == 200
    sent = response.headers["access-control-allow-headers"].lower()
    assert all(name in sent for name in ("x-openai-key", "x-gemini-key", "x-virustotal-key"))


def test_module_names_match_the_headers():
    assert set(user_keys.HEADERS.values()) == {"openai", "gemini", "virustotal"}
