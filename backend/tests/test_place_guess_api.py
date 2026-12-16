"""
test_place_guess_api.py  -  tests for the "Ask AI where this is" endpoints
(api/routes/place_guess.py).

NO INTERNET: the AI is a fake OpenAI (gemini._transport = httpx.MockTransport)
that records every request, so the tests can also prove when NOTHING was
sent. Only OpenAI guesses places (owner's decision 2026-12-16).

WHAT IT CHECKS:
    1. /available says whether the button may be shown, and nothing else.
    2. A photo + OCR text -> the AI's guess; the OCR lines reach the AI as
       data, the file name never does.
    3. Not set up -> status "disabled", nothing sent, no limit used up.
    4. Bad uploads (not a picture, no file, OCR text too long) are refused
       BEFORE anything is sent.
    5. Our limits: per visitor, and for the whole site (429 + Retry-After),
       and refused requests are not counted against the site limit.
    6. The AI's own problems (its 429) come back calmly as a status, 200.
    7. The key never appears in any answer.
    Run with:   uv run pytest
"""

import json

import httpx
import pytest

from app.api.routes import place_guess
from app.core.client_ip import client_key
from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.services import openai_chat
from app.services.location import gemini

KEY = "sk-test-not-real"
GUESS = {
    "place_name": "Harmandir Sahib", "city": "Amritsar", "region": "Punjab", "country": "India",
    "country_code": "IN", "latitude": 31.62, "longitude": 74.8765, "confidence": "high",
    "clues": ["golden temple in a pool"],
}


class FakeAI:
    """A pretend OpenAI chat-completions server."""

    def __init__(self, status: int = 200):
        self.status = status
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": f"bad key {KEY}"}})
        message = {"role": "assistant", "content": json.dumps(GUESS), "refusal": None}
        return httpx.Response(200, json={"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]})

    def sent_question(self, n: int = 0) -> str:
        text, _ = json.loads(self.requests[n].content)["messages"][1]["content"]
        return text["text"]


def use_settings(monkeypatch, **change) -> None:
    settings = Settings(**{"openai_api_key": KEY, "openai_model": "gpt-5.6-luna",
                           "place_detection_enabled": True, **change})
    for module in (gemini, openai_chat):
        monkeypatch.setattr(module, "get_settings", lambda: settings)


@pytest.fixture
def fake(monkeypatch) -> FakeAI:
    """OpenAI set up with a (fake) key, answering through a fake server."""
    use_settings(monkeypatch)
    fake = FakeAI()
    monkeypatch.setattr(gemini, "_transport", httpx.MockTransport(fake.handle))
    return fake


def ask(client, data: bytes, ocr_text: str | None = None, name: str = "my-home-street.jpg"):
    form = {"ocr_text": ocr_text} if ocr_text is not None else {}
    return client.post("/api/place-guess", files={"file": (name, data, "image/jpeg")}, data=form)


# ------------------------------------------------------------ /available --
def test_available_when_set_up(client, fake):
    response = client.get("/api/place-guess/available")
    assert response.status_code == 200
    assert response.json() == {"available": True, "provider": "openai"}


@pytest.mark.parametrize("change", [{"openai_api_key": ""}, {"openai_model": ""}, {"place_detection_enabled": False}])
def test_not_available_when_not_set_up(client, monkeypatch, change):
    use_settings(monkeypatch, **change)
    assert client.get("/api/place-guess/available").json() == {"available": False, "provider": None}


# ------------------------------------------------------------ the guess --
def test_guess_comes_back(client, fake, jpeg_bytes):
    response = ask(client, jpeg_bytes, "GOLDEN TEMPLE ROAD\nਸ੍ਰੀ ਹਰਿਮੰਦਰ ਸਾਹਿਬ")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "found"
    assert body["place_name"] == "Harmandir Sahib" and body["confidence"] == "high"
    assert body["is_ai_guess"] is True
    assert body["sent_text_lines"] == 2
    assert response.headers["cache-control"] == "no-store"

    [request] = fake.requests
    sent = request.content.decode()
    assert "GOLDEN TEMPLE ROAD\\n" in sent                 # OCR lines, inside the JSON body
    assert "my-home-street" not in sent                    # the file name never leaves


def test_without_ocr_text(client, fake, jpeg_bytes):
    response = ask(client, jpeg_bytes)
    assert response.json()["status"] == "found"
    assert response.json()["sent_text_lines"] == 0


def test_not_set_up_sends_nothing_and_uses_no_limit(client, monkeypatch, jpeg_bytes):
    use_settings(monkeypatch, openai_api_key="")
    fake = FakeAI()
    monkeypatch.setattr(gemini, "_transport", httpx.MockTransport(fake.handle))
    monkeypatch.setattr(place_guess, "visitor_limiter", RateLimiter("1/minute", client_key))
    for _ in range(3):
        response = ask(client, jpeg_bytes)
        assert response.status_code == 200
        assert response.json()["status"] == "disabled"
    assert fake.requests == []
    # The visitor's one allowed guess is still there.
    use_settings(monkeypatch)
    assert ask(client, jpeg_bytes).json()["status"] == "found"


# --------------------------------------------------------- bad uploads --
def test_not_a_picture_is_refused_before_sending(client, fake):
    response = ask(client, b"this is not a picture at all")
    assert response.status_code in (400, 415)
    assert fake.requests == []


def test_missing_file_is_refused(client, fake):
    response = client.post("/api/place-guess", data={"ocr_text": "hello"})
    assert response.status_code == 422
    assert fake.requests == []


def test_too_much_ocr_text_is_refused(client, fake, jpeg_bytes):
    response = ask(client, jpeg_bytes, "x" * (place_guess.OCR_TEXT_MAX + 1))
    assert response.status_code == 422
    assert "xxxx" not in response.text                     # no echo of the input
    assert fake.requests == []


# --------------------------------------------------------- our limits --
def test_visitor_limit(client, fake, monkeypatch, jpeg_bytes):
    monkeypatch.setattr(place_guess, "visitor_limiter", RateLimiter("2/minute", client_key))
    assert ask(client, jpeg_bytes).status_code == 200
    assert ask(client, jpeg_bytes).status_code == 200
    refused = ask(client, jpeg_bytes)
    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) >= 1
    assert "wait a minute" in refused.json()["detail"]
    assert len(fake.requests) == 2


def test_site_limit(client, fake, monkeypatch, jpeg_bytes):
    monkeypatch.setattr(place_guess, "site_limiter", RateLimiter("2/day", lambda _r: "whole-site"))
    assert ask(client, jpeg_bytes).status_code == 200
    assert ask(client, jpeg_bytes).status_code == 200
    refused = ask(client, jpeg_bytes)
    assert refused.status_code == 429
    assert "today's limit" in refused.json()["detail"]
    assert len(fake.requests) == 2


def test_visitor_refusals_do_not_use_up_the_site_limit(client, fake, monkeypatch, jpeg_bytes):
    site = RateLimiter("3/day", lambda _r: "whole-site")
    monkeypatch.setattr(place_guess, "visitor_limiter", RateLimiter("1/minute", client_key))
    monkeypatch.setattr(place_guess, "site_limiter", site)
    statuses = [ask(client, jpeg_bytes).status_code for _ in range(4)]
    assert statuses == [200, 429, 429, 429]
    assert site.strategy.get_window_stats(site.item, "whole-site").remaining == 2


# ------------------------------------------------ Google's own problems --
def test_google_busy_is_a_calm_status(client, monkeypatch, jpeg_bytes):
    use_settings(monkeypatch)
    fake = FakeAI(status=429)
    monkeypatch.setattr(gemini, "_transport", httpx.MockTransport(fake.handle))
    response = ask(client, jpeg_bytes)
    assert response.status_code == 200
    assert response.json()["status"] == "busy"


def test_key_never_in_any_answer(client, fake, jpeg_bytes):
    answers = [
        client.get("/api/place-guess/available"),
        ask(client, jpeg_bytes),
        ask(client, b"not a picture"),
    ]
    for response in answers:
        assert KEY not in response.text
