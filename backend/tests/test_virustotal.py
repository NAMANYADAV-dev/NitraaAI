"""
test_virustotal.py  -  "Check on VirusTotal" (services/security/virustotal.py
and api/routes/virustotal.py). VirusTotal is ALWAYS faked: no real calls.

WHAT IT CHECKS:
    1. Answers: found (malicious / suspicious / clean), not found, bad key,
       VirusTotal's own limit, server error, network down, nonsense JSON.
    2. Privacy: only the SHA-256 goes out, in the URL, with the key in the
       x-apikey header; nothing else; no key = nothing sent at all.
    3. The 1-hour memory: a second check is not sent; errors are not kept;
       old answers expire.
    4. The route: only a real SHA-256 is accepted (422 otherwise); the
       per-visitor and whole-site limits (429 + Retry-After); kept answers
       do not count; /available.
    5. Untrusted answers: odd types and huge texts are cleaned.
    Run with:   uv run pytest
"""

import hashlib

import httpx
import pytest

from app.api.routes import virustotal as route
from app.core.config import get_settings
from app.services.security import virustotal

SHA = hashlib.sha256(b"a photo").hexdigest()
OTHER = hashlib.sha256(b"another photo").hexdigest()
FAKE_KEY = "test-key-not-real"


@pytest.fixture
def key(monkeypatch):
    """A (fake) key is set: the check is available."""
    settings = get_settings().model_copy(update={"virustotal_api_key": __import__("pydantic").SecretStr(FAKE_KEY)})
    monkeypatch.setattr(virustotal, "get_settings", lambda: settings)
    return settings


@pytest.fixture
def no_key(monkeypatch):
    settings = get_settings().model_copy(update={"virustotal_api_key": __import__("pydantic").SecretStr("")})
    monkeypatch.setattr(virustotal, "get_settings", lambda: settings)


def fake(monkeypatch, status=200, body=None, error=None):
    """Point VirusTotal at a fake server; returns the list of requests it got."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if error:
            raise error
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    monkeypatch.setattr(virustotal, "_transport", httpx.MockTransport(answer))
    return seen


def file_object(malicious=0, suspicious=0, harmless=0, undetected=60, **extra):
    attributes = {
        "last_analysis_stats": {"malicious": malicious, "suspicious": suspicious, "harmless": harmless,
                                "undetected": undetected, "timeout": 2, "type-unsupported": 8},
        "type_description": "JPEG",
        "first_submission_date": 1_700_000_000,      # 2023-11-14
        "last_analysis_date": 1_760_000_000,         # 2025-10-09
        **extra,
    }
    return {"data": {"id": SHA, "type": "file", "attributes": attributes}}


def check(client, sha=SHA):
    return client.post("/api/virustotal", json={"sha256": sha})


# --------------------------------------------------------------- 1. answers --
def test_found_and_malicious(client, key, monkeypatch):
    fake(monkeypatch, body=file_object(malicious=5, undetected=55))
    body = check(client).json()
    assert body["status"] == "found"
    assert (body["malicious"], body["engines"]) == (5, 60)
    assert body["message"].startswith("5 of 60 antivirus programs call this exact file malicious")
    assert body["type_description"] == "JPEG"
    assert (body["first_seen"], body["last_analysis"]) == ("2023-11-14", "2025-10-09")
    assert body["report_url"] == f"https://www.virustotal.com/gui/file/{SHA}"


def test_found_suspicious_only(client, key, monkeypatch):
    fake(monkeypatch, body=file_object(suspicious=2))
    assert "2 of 62 call it suspicious" in check(client).json()["message"]


def test_found_and_clean(client, key, monkeypatch):
    fake(monkeypatch, body=file_object(harmless=3, undetected=57))
    body = check(client).json()
    assert body["status"] == "found" and body["malicious"] == 0
    assert "none of 60 antivirus programs flag it" in body["message"]


def test_not_found_is_normal(client, key, monkeypatch):
    fake(monkeypatch, status=404, body={"error": {"code": "NotFoundError"}})
    body = check(client).json()
    assert body["status"] == "not_found"
    assert "normal for a personal photo" in body["message"]


@pytest.mark.parametrize("status, expected", [
    (401, "bad_key"), (403, "bad_key"), (429, "limit"), (500, "unavailable"), (503, "unavailable"), (302, "unavailable"),
])
def test_problems_become_a_status(client, key, monkeypatch, status, expected):
    fake(monkeypatch, status=status, body={})
    response = check(client)
    assert response.status_code == 200
    assert response.json()["status"] == expected


def test_network_down(client, key, monkeypatch):
    fake(monkeypatch, error=httpx.ConnectError("down"))
    assert check(client).json()["status"] == "unavailable"


def test_nonsense_json(client, key, monkeypatch):
    def answer(_request):
        return httpx.Response(200, content=b"<html>not json</html>")
    monkeypatch.setattr(virustotal, "_transport", httpx.MockTransport(answer))
    assert check(client).json()["status"] == "unavailable"


# --------------------------------------------------------------- 2. privacy --
def test_only_the_fingerprint_is_sent(client, key, monkeypatch):
    seen = fake(monkeypatch, body=file_object())
    check(client)
    assert len(seen) == 1
    request = seen[0]
    assert request.method == "GET"
    assert str(request.url) == f"https://www.virustotal.com/api/v3/files/{SHA}"
    assert request.headers["x-apikey"] == FAKE_KEY
    assert request.content == b""                     # no body: nothing else goes out


def test_no_key_sends_nothing(client, no_key, monkeypatch):
    seen = fake(monkeypatch, body=file_object())
    body = check(client).json()
    assert body["status"] == "disabled" and seen == []
    assert client.get("/api/virustotal/available").json() == {"available": False}


def test_switched_off_sends_nothing(client, monkeypatch):
    settings = get_settings().model_copy(update={
        "virustotal_api_key": __import__("pydantic").SecretStr(FAKE_KEY), "virustotal_enabled": False})
    monkeypatch.setattr(virustotal, "get_settings", lambda: settings)
    seen = fake(monkeypatch, body=file_object())
    assert check(client).json()["status"] == "disabled" and seen == []


def test_available_says_nothing_about_the_key(client, key):
    response = client.get("/api/virustotal/available")
    assert response.json() == {"available": True}
    assert FAKE_KEY not in response.text


# ---------------------------------------------------------- 3. the memory --
def test_second_check_comes_from_memory(client, key, monkeypatch):
    seen = fake(monkeypatch, body=file_object())
    first, second = check(client).json(), check(client).json()
    assert len(seen) == 1
    assert first["cached"] is False and second["cached"] is True
    assert second["malicious"] == first["malicious"]


def test_not_found_is_kept_but_errors_are_not(client, key, monkeypatch):
    seen = fake(monkeypatch, status=404, body={})
    check(client), check(client)
    assert len(seen) == 1
    seen = fake(monkeypatch, status=503, body={})
    check(client, OTHER), check(client, OTHER)
    assert len(seen) == 2


def test_kept_answers_expire(client, key, monkeypatch):
    seen = fake(monkeypatch, body=file_object())
    check(client)
    monkeypatch.setattr(virustotal, "CACHE_TTL_S", -1.0)
    check(client)
    assert len(seen) == 2


# ---------------------------------------------------------------- 4. route --
@pytest.mark.parametrize("payload", [
    {"sha256": SHA.upper()}, {"sha256": SHA[:63]}, {"sha256": SHA + "0"}, {"sha256": "g" * 64},
    {"sha256": hashlib.md5(b"x").hexdigest()}, {"sha256": SHA, "file": "abc"}, {}, {"sha256": 12},
], ids=["upper", "short", "long", "not-hex", "md5", "extra-field", "empty", "number"])
def test_only_a_sha256_is_accepted(client, key, monkeypatch, payload):
    seen = fake(monkeypatch, body=file_object())
    response = client.post("/api/virustotal", json=payload)
    if payload == {"sha256": SHA, "file": "abc"}:
        # An extra field is ignored, and it is NOT sent: only the hash goes out.
        assert response.status_code == 200 and seen[0].content == b""
    else:
        assert response.status_code == 422 and seen == []


def test_visitor_limit(client, key, monkeypatch):
    monkeypatch.setattr(route, "visitor_limiter", route.RateLimiter("2/minute", route.client_key))
    fake(monkeypatch, status=404, body={})
    hashes = [hashlib.sha256(bytes([i])).hexdigest() for i in range(3)]
    assert [check(client, h).status_code for h in hashes] == [200, 200, 429]
    assert "Retry-After" in check(client, hashes[2]).headers


def test_site_daily_limit(client, key, monkeypatch):
    monkeypatch.setattr(route, "site_daily_limiter", route.RateLimiter("1/day", lambda _r: "whole-site"))
    fake(monkeypatch, status=404, body={})
    assert check(client, SHA).status_code == 200
    response = check(client, OTHER)
    assert response.status_code == 429 and "today's limit" in response.json()["detail"]


def test_kept_answers_do_not_use_up_the_limits(client, key, monkeypatch):
    monkeypatch.setattr(route, "visitor_limiter", route.RateLimiter("1/minute", route.client_key))
    seen = fake(monkeypatch, body=file_object())
    assert [check(client).status_code for _ in range(4)] == [200] * 4
    assert len(seen) == 1


def test_default_limits_follow_the_free_api():
    settings = get_settings()
    assert settings.virustotal_site_minute_limit == "4/minute"
    assert settings.virustotal_site_daily_limit == "500/day"


# ------------------------------------------------------ 5. untrusted data --
def test_odd_answers_are_cleaned(client, key, monkeypatch):
    body = file_object(type_description="X" * 5000, first_submission_date="yesterday", last_analysis_date=-5)
    body["data"]["attributes"]["last_analysis_stats"] = {"malicious": "lots", "undetected": 10**9, "harmless": 4}
    fake(monkeypatch, body=body)
    result = check(client).json()
    assert result["status"] == "found"
    assert (result["malicious"], result["undetected"], result["harmless"]) == (0, 0, 4)
    assert len(result["type_description"]) == virustotal.MAX_TEXT
    assert result["first_seen"] is None and result["last_analysis"] is None


def test_empty_or_strange_json_shapes(client, key, monkeypatch):
    for body in ({}, {"data": []}, {"data": {"attributes": "x"}}, []):
        virustotal.clear_cache()
        fake(monkeypatch, body=body)
        result = check(client).json()
        assert result["status"] == "found" and result["engines"] == 0
