"""
Tests for OpenAI (services/openai_chat.py), which since the owner's
decision of 2026-12-16 does ONE job: the place guess (location/gemini.py).
The phone jobs (device/phone_lookup.py) use only the Gemini key.

NO INTERNET: a fake OpenAI (httpx.MockTransport) records every request.

WHAT IT CHECKS:
    1. Which AI: the place guess needs OPENAI_API_KEY (no Gemini stand-in);
       the availability route names it so the website can tell the user first.
    2. The place guess through OpenAI: what is sent (the cleaned JPEG copy,
       the key only in the Authorization header, store=false, strict JSON
       schema), the answer read and checked like Gemini's, source "OpenAI".
    3. A model that refuses reasoning_effort is asked again without it.
    4. Refusals and filters -> blocked; cut-off answers, errors -> unavailable;
       429 -> busy. OpenAI's error texts (and the key) never come back.
    5. The phone lookup never goes to OpenAI, even when its key is set.
"""

import base64
import io
import json

import httpx
import pytest
from PIL import Image

from app.core.config import Settings
from app.services import openai_chat
from app.services.device import phone_lookup
from app.services.location import gemini

OPENAI_KEY = "sk-test-not-real"        # short: never looks like a real key
GEMINI_KEY = "gemini-test-not-real"

PLACE = {"place_name": "Golden Temple", "city": "Amritsar", "region": "Punjab", "country": "India",
         "country_code": "IN", "latitude": 31.62, "longitude": 74.8765, "confidence": "high",
         "clues": ["golden dome", "holy pool"]}


def reply(content, *, finish="stop", refusal=None) -> dict:
    message = {"role": "assistant", "content": json.dumps(content) if isinstance(content, dict) else content,
               "refusal": refusal}
    return {"id": "x", "object": "chat.completion", "choices": [{"index": 0, "message": message, "finish_reason": finish}]}


class FakeOpenAI:
    """Answers each request with the next item of `replies` (a dict = 200
    JSON, an int = that status, an httpx.Response as is)."""

    def __init__(self, *replies):
        self.replies = list(replies) or [reply(PLACE)]
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.replies[min(len(self.requests), len(self.replies)) - 1]
        if isinstance(item, httpx.Response):
            return item
        if isinstance(item, int):
            return httpx.Response(item, json={"error": {"message": f"Incorrect API key provided: {OPENAI_KEY}"}})
        return httpx.Response(200, json=item)

    def body(self, n: int = 0) -> dict:
        return json.loads(self.requests[n].content)


def use(monkeypatch, *, openai_key=OPENAI_KEY, gemini_key=GEMINI_KEY, **change) -> None:
    settings = Settings(**{"openai_api_key": openai_key, "openai_model": "gpt-5.6-luna", "gemini_api_key": gemini_key,
                           "gemini_model": "gemini-3.5-flash-lite", "place_detection_enabled": True,
                           "device_lookup_enabled": True, **change})
    for module in (openai_chat, gemini, phone_lookup):
        monkeypatch.setattr(module, "get_settings", lambda: settings)


@pytest.fixture
def fake(monkeypatch) -> FakeOpenAI:
    fake = FakeOpenAI()
    use(monkeypatch)
    monkeypatch.setattr(gemini, "_transport", httpx.MockTransport(fake.handle))
    monkeypatch.setattr(phone_lookup, "_transport", httpx.MockTransport(fake.handle))
    return fake


def photo() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (2000, 1500), (200, 160, 60)).save(out, "JPEG")
    return out.getvalue()


def guess(ocr=None):
    import asyncio
    return asyncio.run(gemini.guess_place(photo(), ocr))


# ------------------------------------------------------- 1. which AI --
def test_openai_when_its_key_is_set(monkeypatch):
    use(monkeypatch)
    assert gemini.provider() == "openai"


def test_no_place_guess_without_openai_key(monkeypatch):
    use(monkeypatch, openai_key="")                  # a Gemini key alone is not enough
    assert gemini.provider() is None and guess().status == "disabled"


def test_openai_alone_is_enough(monkeypatch):
    use(monkeypatch, gemini_key="")
    assert gemini.provider() == "openai" and gemini.is_available()


@pytest.mark.parametrize("change", [
    {"place_detection_enabled": False},
    {"openai_model": ""},
    {"openai_model": "gpt/../../x"},
    {"openai_api_key": "sk-bad\nkey"},
])
def test_openai_not_used_when_not_set_up_right(monkeypatch, change):
    use(monkeypatch, gemini_key="", **change)
    assert openai_chat.setup() is None


def test_nothing_set_up_is_disabled(monkeypatch):
    use(monkeypatch, openai_key="", gemini_key="")
    assert gemini.provider() is None and guess().status == "disabled"


def test_availability_names_openai(client, fake):
    assert client.get("/api/place-guess/available").json() == {"available": True, "provider": "openai"}


# ------------------------------------------- 2. the guess via OpenAI --
def test_guess_through_openai(fake):
    result = guess(["GOLDEN TEMPLE ROAD"])
    assert result.status == "found" and result.place_name == "Golden Temple"
    assert result.source == "OpenAI" and result.model == "gpt-5.6-luna"
    assert (result.latitude, result.longitude) == (31.62, 74.8765)
    assert result.sent_width == 1280 and result.sent_text_lines == 1


def test_what_is_sent_to_openai(fake):
    guess(["GOLDEN TEMPLE ROAD"])
    sent = fake.requests[0]
    assert str(sent.url) == "https://api.openai.com/v1/chat/completions"
    assert sent.headers["authorization"] == f"Bearer {OPENAI_KEY}"
    body = fake.body()
    assert OPENAI_KEY not in sent.content.decode()                   # the key only in the header
    assert body["model"] == "gpt-5.6-luna" and body["store"] is False
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"] == gemini.ANSWER_SCHEMA
    assert body["reasoning_effort"] == "low"
    system, user = body["messages"]
    assert system["role"] == "system" and system["content"] == gemini.SYSTEM_INSTRUCTION
    text, image = user["content"]
    assert "<ocr_text>\nGOLDEN TEMPLE ROAD\n</ocr_text>" in text["text"]
    url = image["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    sent_image = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
    assert max(sent_image.size) == 1280 and not sent_image.getexif()  # the small, cleaned copy


def test_gemini_is_not_asked_when_openai_is_used(fake):
    guess()
    assert all(r.url.host == "api.openai.com" for r in fake.requests)


def test_answer_is_checked_like_geminis(monkeypatch, fake):
    fake.replies = [reply({**PLACE, "latitude": 123, "country_code": "IND", "clues": ["x" * 500] * 9})]
    result = guess()
    assert result.latitude is None and result.longitude is None and result.country_code is None
    assert len(result.clues) == gemini.MAX_CLUES and all(len(c) <= gemini.MAX_CLUE for c in result.clues)


# ------------------------------------------------ 3. reasoning retry --
def test_model_without_reasoning_is_asked_again(fake):
    fake.replies = [httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'reasoning_effort'"}}),
                    reply(PLACE)]
    assert guess().status == "found"
    assert len(fake.requests) == 2 and "reasoning_effort" not in fake.body(1)


def test_other_400s_are_not_retried(fake):
    fake.replies = [400]
    assert guess().status == "unavailable" and len(fake.requests) == 1


# ---------------------------------------------- 4. refusals / errors --
def test_refusal_is_blocked(fake):
    fake.replies = [reply(None, refusal="I can't help with that.")]
    result = guess()
    assert result.status == "blocked" and result.reason.startswith("OpenAI's")


def test_content_filter_is_blocked(fake):
    fake.replies = [reply(None, finish="content_filter")]
    assert guess().status == "blocked"


@pytest.mark.parametrize("answer", [
    reply('{"place_name": "Gold', finish="length"),
    reply("not json"),
    reply({"place_name": "X"}),                 # no confidence
    {"choices": []},
    {"choices": [{"message": "odd"}]},
])
def test_bad_answers_are_unavailable(fake, answer):
    fake.replies = [answer]
    assert guess().status == "unavailable"


def test_busy_and_errors_never_echo_the_key(fake):
    for status, expected in [(429, "busy"), (401, "unavailable"), (500, "unavailable")]:
        fake.replies = [status]
        result = guess()
        assert result.status == expected
        assert OPENAI_KEY not in result.model_dump_json() and "Incorrect" not in result.model_dump_json()


def test_route_guess_through_openai(client, fake, jpeg_bytes):
    body = client.post("/api/place-guess", files={"file": ("x.jpg", jpeg_bytes, "image/jpeg")}).json()
    assert body["status"] == "found" and body["source"] == "OpenAI"
    assert OPENAI_KEY not in json.dumps(body)


# ------------------------------------------------- 5. phone lookup --
def test_phone_lookup_never_uses_openai(monkeypatch):
    use(monkeypatch)                                 # BOTH keys set
    seen = []
    monkeypatch.setattr(phone_lookup, "_transport", httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(503)))
    import asyncio
    asyncio.run(phone_lookup.lookup_device("OPPO", "CPH1809"))
    assert seen and all(r.url.host == "generativelanguage.googleapis.com" for r in seen)


def test_phone_lookup_off_without_gemini_key(monkeypatch):
    use(monkeypatch, gemini_key="")                  # OpenAI alone does not run it
    import asyncio
    assert asyncio.run(phone_lookup.lookup_device("OPPO", "CPH1809")).status == "disabled"


def test_phone_lookup_stays_on_gemini_without_openai_key(monkeypatch):
    use(monkeypatch, openai_key="")
    seen = []
    monkeypatch.setattr(phone_lookup, "_transport", httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(503)))
    import asyncio
    asyncio.run(phone_lookup.lookup_device("OPPO", "CPH1809"))
    assert seen and seen[0].url.host == "generativelanguage.googleapis.com"
