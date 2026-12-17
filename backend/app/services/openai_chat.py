"""
openai_chat.py  -  OpenAI as an optional, PAID stand-in for the free Gemini key.

WHEN IT IS USED:
    When the site owner sets OPENAI_API_KEY in backend/.env, the AI place
    guess (location/gemini.py) and the phone lookup (device/phone_lookup.py)
    ask OpenAI instead of Gemini. Empty = Gemini, as before. Nothing else
    changes: the same instructions, the same JSON answer shape, the same
    checks on the answer, the same limits (which now also cap the bill).

THE CALL (Chat Completions, https://api.openai.com/v1/chat/completions):
    - the instructions as a "system" message; the question (and, for the
      place guess, the cleaned JPEG copy as a data: URL) as the user message;
    - response_format json_schema with strict=true: the answer must match
      our schema;
    - store=false: OpenAI is asked not to keep the conversation for its
      dashboards / evaluations (API data is not used for training by
      default; OpenAI may keep it up to 30 days for abuse checks);
    - reasoning_effort="low" (short thinking; "minimal" and "none" are each
      refused by one model family); a model that does not
      take it gets the same request without it (like Gemini's thinking).

THE KEY:
    Sent only in the Authorization header to api.openai.com; never logged,
    never returned. OpenAI's error texts are never passed on.
"""

import base64
import re
from typing import Any, NamedTuple

import httpx

from app.core.config import get_settings
from app.core.user_keys import choose

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
REASONING_EFFORT = "low"            # accepted by the gpt-5 and gpt-5.x families
SOURCE = "OpenAI"


class OpenAISetup(NamedTuple):
    key: str
    model: str
    # "visitor" = the visitor's own key (Settings panel), "site" = .env.
    owner: str = "site"


def setup() -> OpenAISetup | None:
    """(key, model, owner) when OpenAI should be used, else None: no key, no
    model, AI switched off, or a model name with odd characters. The key is
    the visitor's own when they sent one (core/user_keys.py), else the site's."""
    settings = get_settings()
    chosen = choose("openai", settings.openai_api_key.get_secret_value())
    model = settings.openai_model.strip()
    if not settings.place_detection_enabled or chosen is None or not model:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._:-]+", model) or not chosen.key.isprintable():
        return None
    return OpenAISetup(chosen.key, model, chosen.owner)


def request_body(
    model: str, system: str, question: str, schema: dict[str, Any], name: str,
    max_tokens: int, jpeg: bytes | None = None, reasoning: bool = True,
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": question}]
    if jpeg is not None:
        content.append({
            "type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii"), "detail": "high"},
        })
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
        "max_completion_tokens": max_tokens,
        "store": False,
    }
    if reasoning:
        body["reasoning_effort"] = REASONING_EFFORT
    return body


def _refuses_reasoning(response: httpx.Response) -> bool:
    return response.status_code == 400 and "reasoning" in response.text.lower()


async def ask(client: httpx.AsyncClient, ai: OpenAISetup, **body: Any) -> httpx.Response:
    """POST the question; again without reasoning_effort if the model refuses it."""
    headers = {"Authorization": f"Bearer {ai.key}", "Content-Type": "application/json"}
    response = await client.post(OPENAI_URL, json=request_body(ai.model, **body), headers=headers)
    if _refuses_reasoning(response):
        response = await client.post(OPENAI_URL, json=request_body(ai.model, reasoning=False, **body), headers=headers)
    return response


def answer_text(answer: Any) -> tuple[str | None, str | None]:
    """(the JSON text the model wrote, or None; "blocked" if it refused)."""
    if not isinstance(answer, dict):
        return None, None
    choices = answer.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return None, None
    first = choices[0]
    if first.get("finish_reason") == "content_filter":
        return None, "blocked"
    message = first.get("message")
    if not isinstance(message, dict):
        return None, None
    if isinstance(message.get("refusal"), str) and message["refusal"].strip():
        return None, "blocked"
    if first.get("finish_reason") == "length":       # cut off: the JSON is not whole
        return None, None
    text = message.get("content")
    return (text if isinstance(text, str) and text else None), None
