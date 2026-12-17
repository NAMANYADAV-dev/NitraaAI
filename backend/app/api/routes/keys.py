"""
keys.py  -  the Settings panel's "Test key" button (bring your own key).

    POST /api/keys/test   {"provider": "openai" | "gemini" | "virustotal"}
                          with the key in its header (X-OpenAI-Key, ...)

WHAT IT DOES:
    Asks the service one small question that only a working key can answer,
    and says "ok", "refused", "limit" or "unavailable" in one plain sentence:

        OpenAI      GET /v1/models               free; checks the key, NOT the credit
        Gemini      GET /v1beta/models           free
        VirusTotal  look up the EICAR test file  uses 1 of the key's own requests

SAFETY:
    - Only the VISITOR's own key (core/user_keys.py) is ever tested: this
      route never touches the site's keys from .env, so it cannot be used to
      probe or spend them. No key sent -> "missing", nothing is called.
    - The service's own error text is never passed on (it could echo the key).
    - The key goes in a header, never in a URL, so it is in no log.
    - A small per-visitor limit, so the button cannot be used to hammer the
      services through our server.
"""

from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core.client_ip import client_key
from app.core.rate_limit import RateLimiter
from app.core.user_keys import Provider, visitor_key

router = APIRouter(tags=["settings"])

TEST_RATE_LIMIT = "6/minute"          # per visitor
TIMEOUT_S = 10.0

OPENAI_URL = "https://api.openai.com/v1/models"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
# The EICAR anti-virus test file: every VirusTotal key can look it up.
EICAR_SHA256 = "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"
VIRUSTOTAL_URL = f"https://www.virustotal.com/api/v3/files/{EICAR_SHA256}"

NAMES: dict[Provider, str] = {"openai": "OpenAI", "gemini": "Gemini", "virustotal": "VirusTotal"}

visitor_limiter = RateLimiter(TEST_RATE_LIMIT, client_key)
_transport: httpx.AsyncBaseTransport | None = None   # tests put a fake here


class KeyTestRequest(BaseModel):
    provider: Provider


class KeyTestResult(BaseModel):
    provider: Provider
    status: Literal["ok", "refused", "limit", "unavailable", "missing"]
    message: str


def _request(provider: Provider, key: str) -> tuple[str, dict[str, str]]:
    """(address, headers) of the one small question for this service."""
    if provider == "openai":
        return OPENAI_URL, {"Authorization": f"Bearer {key}"}
    if provider == "gemini":
        return GEMINI_URL, {"x-goog-api-key": key}
    return VIRUSTOTAL_URL, {"x-apikey": key, "accept": "application/json"}


def _verdict(provider: Provider, status_code: int) -> KeyTestResult:
    name = NAMES[provider]

    def result(status: str, message: str) -> KeyTestResult:
        return KeyTestResult(provider=provider, status=status, message=message)  # type: ignore[arg-type]

    # VirusTotal answers 404 when it does not know a file: the key worked.
    if status_code == 200 or (provider == "virustotal" and status_code == 404):
        if provider == "openai":
            return result("ok", "OpenAI accepted your key. (This test does not check whether the account has credit.)")
        return result("ok", f"{name} accepted your key.")
    if status_code == 429:
        return result("limit", f"{name} accepted the key but says its limit is used up right now. Try again later.")
    # Google says 400 "API key not valid"; the others 401 / 403.
    if status_code in (401, 403) or (provider == "gemini" and status_code == 400):
        return result("refused", f"{name} refused this key. Check that you copied all of it.")
    return result("unavailable", f"{name} did not answer properly. Please try again later.")


@router.post("/keys/test", response_model=KeyTestResult)
async def test_key(request: Request, body: KeyTestRequest) -> KeyTestResult:
    key = visitor_key(body.provider)
    if not key:
        return KeyTestResult(provider=body.provider, status="missing",
                             message=f"No {NAMES[body.provider]} key was sent, or it does not look like a key.")

    allowed, retry_after = visitor_limiter.allow(request)
    if not allowed:
        raise HTTPException(status_code=429, detail="You tested keys many times in a short while. Please wait a minute.",
                            headers={"Retry-After": str(retry_after)})

    url, headers = _request(body.provider, key)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as client:
            response = await client.get(url, headers=headers)
    except httpx.HTTPError:
        return KeyTestResult(provider=body.provider, status="unavailable",
                             message=f"{NAMES[body.provider]} could not be reached. Please try again later.")
    return _verdict(body.provider, response.status_code)
