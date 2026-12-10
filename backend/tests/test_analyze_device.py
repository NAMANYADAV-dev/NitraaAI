"""
test_analyze_device.py  -  the phone lookup inside POST /api/analyze.

NO INTERNET: phone_lookup talks to a FAKE Gemini (httpx.MockTransport).

WHAT IT CHECKS:
    1. A photo whose EXIF names a phone gets `device` in the result, and
       only the make/model TEXT went out (no picture).
    2. The answer never changes the score, verdict or findings.
    3. No model in the EXIF -> "skipped", nothing sent.
    4. Google failing never breaks the analysis (still 200).
    5. The same phone uploaded twice is asked once.
    6. If the analysis stops early (503), the waiting lookup is cancelled.
    Run with:   uv run pytest
"""

import asyncio
import io
import time

import httpx
from fastapi import HTTPException
from PIL import Image

from app.api.routes import analyze
from app.services.device import phone_lookup
from tests.test_phone_lookup import FakeGemini, use_settings


def _jpeg(make: str | None = "OPPO", model: str | None = "CPH1809") -> bytes:
    exif = Image.Exif()
    if make:
        exif[0x010F] = make     # Make
    if model:
        exif[0x0110] = model    # Model
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), "blue").save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def _post(client, data: bytes):
    return client.post("/api/analyze", files={"file": ("photo.jpg", data, "image/jpeg")})


def _use_fake(monkeypatch, fake: FakeGemini) -> FakeGemini:
    use_settings(monkeypatch)
    monkeypatch.setattr(phone_lookup, "_transport", httpx.MockTransport(fake.handle))
    phone_lookup.clear_cache()
    return fake


def test_phone_in_exif_is_looked_up(client, monkeypatch):
    fake = _use_fake(monkeypatch, FakeGemini())
    response = _post(client, _jpeg())
    assert response.status_code == 200
    device = response.json()["device"]
    assert device["status"] == "found"
    assert device["device_name"] == "OPPO A5"
    assert device["launch_date"] == "2018-07"
    assert device["is_ai_answer"] is True
    # Exactly one request, text only: no picture went to Google.
    assert len(fake.requests) == 1
    parts = fake.body()["contents"][0]["parts"]
    assert len(parts) == 1 and set(parts[0]) == {"text"}
    assert "CPH1809" in parts[0]["text"]
    assert b"inlineData" not in fake.requests[0].content


def test_answer_never_changes_the_score(client, monkeypatch):
    _use_fake(monkeypatch, FakeGemini())
    with_answer = _post(client, _jpeg()).json()
    _use_fake(monkeypatch, FakeGemini(500))
    without = _post(client, _jpeg()).json()
    assert with_answer["device"]["status"] == "found"
    assert without["device"]["status"] == "unavailable"
    for key in ("risk_score", "verdict", "verdict_summary", "verdict_reasons", "findings"):
        assert with_answer[key] == without[key], key


def test_no_model_means_skipped_and_nothing_sent(client, monkeypatch):
    fake = _use_fake(monkeypatch, FakeGemini())
    device = _post(client, _jpeg(make=None, model=None)).json()["device"]
    assert device["status"] == "skipped"
    assert fake.requests == []


def test_google_failing_never_breaks_the_analysis(client, monkeypatch):
    _use_fake(monkeypatch, FakeGemini(httpx.ConnectError("no network")))
    response = _post(client, _jpeg())
    assert response.status_code == 200
    assert response.json()["device"]["status"] == "unavailable"
    assert response.json()["verdict"] != "unchecked"


def test_same_phone_twice_is_asked_once(client, monkeypatch):
    fake = _use_fake(monkeypatch, FakeGemini())
    _post(client, _jpeg())
    second = _post(client, _jpeg(make="oppo", model="cph1809")).json()["device"]
    assert second["status"] == "found"
    assert len(fake.requests) == 1


def test_lookup_is_cancelled_when_the_analysis_stops(client, monkeypatch):
    finished = []

    async def slow(request):
        await asyncio.sleep(1.5)
        finished.append(True)
        return httpx.Response(500)

    use_settings(monkeypatch)
    monkeypatch.setattr(phone_lookup, "_transport", httpx.MockTransport(slow))
    monkeypatch.setattr(phone_lookup, "TIMEOUT_S", 5.0)

    def time_is_up(data):
        raise HTTPException(503, "Analysis took too long.")

    monkeypatch.setattr(analyze, "analyze_pca", time_is_up)
    started = time.monotonic()
    response = _post(client, _jpeg())
    assert response.status_code == 503
    assert time.monotonic() - started < 1.4     # did not wait for Google
    time.sleep(0.3)
    assert finished == []                        # the request was stopped
