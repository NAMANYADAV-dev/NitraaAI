"""
test_analyze_device_facts.py  -  device facts inside POST /api/analyze
(software version from the photo, endoflife.date support status, NVD bugs).

NO INTERNET: the fake endoflife.date (FakeEol, test_eol.py) and the fake
NVD (FakeNvd, test_cves.py) answer instead.

WHAT IT CHECKS:
    1. An iPhone photo with "17.2.1" in Software gets all three fields:
       device_software, device_support and device_cves.
    2. They never change the score, verdict or findings.
    3. No version in the photo: no NVD request, nothing guessed.
    4. Both sites down never break the analysis (still 200).
    5. Too slow -> "unavailable" after DEVICE_FACTS_WAIT_S, analysis done.
    6. If the analysis stops early (503), the lookups are cancelled.
    Run with:   uv run pytest
"""

import asyncio
import io
import time

import httpx
from fastapi import HTTPException
from PIL import Image

from app.api.routes import analyze
from app.services.device import cves, eol
from tests.test_cves import REAL_TRAPS, FakeNvd
from tests.test_eol import FakeEol


def _jpeg(make="Apple", model="iPhone XR", software="17.2.1") -> bytes:
    exif = Image.Exif()
    for tag, value in ((0x010F, make), (0x0110, model), (0x0131, software)):   # Make, Model, Software
        if value:
            exif[tag] = value
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), "green").save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def _post(client, data: bytes):
    return client.post("/api/analyze", files={"file": ("photo.jpg", data, "image/jpeg")})


def _sites_up(monkeypatch) -> tuple[FakeEol, FakeNvd]:
    fake_eol, fake_nvd = FakeEol(), FakeNvd(REAL_TRAPS)
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(fake_eol))
    monkeypatch.setattr(cves, "_transport", httpx.MockTransport(fake_nvd))
    return fake_eol, fake_nvd


def test_iphone_photo_gets_all_three_fields(client, monkeypatch):
    _sites_up(monkeypatch)
    response = _post(client, _jpeg())
    assert response.status_code == 200
    body = response.json()

    software = body["device_software"]
    assert (software["os"], software["version"], software["major"]) == ("ios", "17.2.1", "17")

    support = body["device_support"]
    assert support["status"] == "found"
    assert support["device"]["name"] == "iPhone XR"
    assert support["device"]["security_updates"] == "ended"
    assert support["software"]["name"] == "iOS 17"
    assert support["software"]["behind_latest"] is True

    report = body["device_cves"]
    assert report["status"] == "found"
    assert report["total"] == 1
    assert report["exploited"][0]["id"] == "CVE-2024-23222"
    assert report["exploited"][0]["fixed_in"] == "17.3"


def test_facts_never_change_the_score(client, monkeypatch):
    without = _post(client, _jpeg()).json()          # sites down (conftest's fakes)
    _sites_up(monkeypatch)
    with_facts = _post(client, _jpeg()).json()
    assert without["device_cves"]["status"] == "unavailable"
    assert with_facts["device_cves"]["status"] == "found"
    for key in ("risk_score", "verdict", "verdict_summary", "verdict_reasons", "findings"):
        assert with_facts[key] == without[key], key
    assert not any(f["tool"] in ("eol", "cves") for f in with_facts["findings"])


def test_no_version_means_no_nvd_request(client, monkeypatch):
    fake_eol, fake_nvd = _sites_up(monkeypatch)
    body = _post(client, _jpeg(make="OPPO", model="CPH1809", software="MediaTek Camera Application")).json()
    assert body["device_software"] is None
    assert body["device_support"]["status"] == "none"
    assert body["device_cves"]["status"] == "skipped"
    assert fake_nvd.requests == []
    assert fake_eol.requests == []          # OPPO has no list: nothing asked


def test_no_exif_at_all_is_skipped(client, monkeypatch):
    fake_eol, fake_nvd = _sites_up(monkeypatch)
    body = _post(client, _jpeg(make=None, model=None, software=None)).json()
    assert body["device_software"] is None
    assert body["device_support"]["status"] == "skipped"
    assert body["device_cves"]["status"] == "skipped"
    assert fake_eol.requests == [] and fake_nvd.requests == []


def test_sites_down_never_break_the_analysis(client):
    # conftest.py's default fakes answer 503.
    response = _post(client, _jpeg())
    assert response.status_code == 200
    body = response.json()
    assert body["device_software"]["version"] == "17.2.1"     # read locally, still there
    assert body["device_support"]["status"] == "unavailable"
    assert body["device_cves"]["status"] == "unavailable"
    assert body["verdict"] != "unchecked"


def _slow_server(finished: list):
    async def slow(request):
        await asyncio.sleep(1.5)
        finished.append(True)
        return httpx.Response(503)
    return httpx.MockTransport(slow)


def test_too_slow_becomes_unavailable(client, monkeypatch):
    finished: list = []
    monkeypatch.setattr(eol, "_transport", _slow_server(finished))
    monkeypatch.setattr(cves, "_transport", _slow_server(finished))
    monkeypatch.setattr(analyze, "DEVICE_FACTS_WAIT_S", 0.3)
    response = _post(client, _jpeg())
    assert response.status_code == 200
    body = response.json()
    for field in ("device_support", "device_cves"):
        assert body[field]["status"] == "unavailable"
        assert "took too long" in body[field]["reason"]


def test_lookups_are_cancelled_when_the_analysis_stops(client, monkeypatch):
    finished: list = []
    monkeypatch.setattr(eol, "_transport", _slow_server(finished))
    monkeypatch.setattr(cves, "_transport", _slow_server(finished))

    def time_is_up(data):
        raise HTTPException(503, "Analysis took too long.")

    monkeypatch.setattr(analyze, "analyze_pca", time_is_up)
    started = time.monotonic()
    response = _post(client, _jpeg())
    assert response.status_code == 503
    assert time.monotonic() - started < 1.4     # did not wait for the sites
    time.sleep(0.3)
    assert finished == []                        # the requests were stopped


# ------------------------------------------- Gemini explains the old bugs --
def test_old_phone_gets_a_bug_explanation_that_never_scores(client, monkeypatch):
    from app.services.device import vuln_explain
    from tests.test_vuln_explain import FakeGemini, gemini_says, use

    _sites_up(monkeypatch)
    use(monkeypatch)                                       # test key, not backend/.env
    without = _post(client, _jpeg()).json()               # Gemini answers 503 (conftest's fake)
    assert without["device_vulns"]["status"] == "unavailable"

    vuln_explain.clear_cache()
    fake = FakeGemini(gemini_says({"summary": "Old software with holes attackers use.",
                                   "bugs": [{"id": "CVE-2024-23222", "what_it_means": "A bad web page can run code."}],
                                   "advice": "Update to iOS 17.3 or later."}))
    monkeypatch.setattr(vuln_explain, "_transport", httpx.MockTransport(fake.handle))
    body = _post(client, _jpeg()).json()

    vulns = body["device_vulns"]
    assert vulns["status"] == "found" and vulns["is_ai_answer"] is True
    assert vulns["bugs"][0]["id"] == "CVE-2024-23222" and vulns["bugs"][0]["exploited"] is True
    assert len(fake.requests) == 1
    assert b"image/jpeg" not in fake.requests[0].content          # never the photo
    for key in ("risk_score", "verdict", "verdict_summary", "verdict_reasons", "findings"):
        assert body[key] == without[key], key


def test_no_bug_list_means_no_explanation(client):
    # conftest's fakes: NVD down -> nothing to explain, nothing sent.
    body = _post(client, _jpeg()).json()
    assert body["device_cves"]["status"] == "unavailable"
    assert body["device_vulns"]["status"] == "skipped"
