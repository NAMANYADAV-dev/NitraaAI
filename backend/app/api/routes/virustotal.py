"""
virustotal.py  -  "Check on VirusTotal" (Hashes tab):
    POST /api/virustotal              {"sha256": "..."} -> VirusTotalResult
    GET  /api/virustotal/available    should the website show the button?

WHAT IT DOES:
    The website sends ONLY the file's SHA-256 (it already has it from
    /api/analyze), never the file. Our server asks VirusTotal with the
    site's key (services/security/virustotal.py). Problems on VirusTotal's
    side come back as the result's `status` with a 200; only OUR checks
    give errors.

THE CHECKS, IN ORDER:
    1. The global limit (RATE_LIMIT) - every route.
    2. The body must be exactly {"sha256": 64 hex characters} (422 if not):
       nothing else can be smuggled out to VirusTotal.
    3. Not set up -> status "disabled", no limit used.
    4. An answer kept from the last hour -> returned, no limit used.
    5. The limits, because the FREE VirusTotal API allows 4 requests a
       minute and 500 a day for the whole key: VIRUSTOTAL_RATE_LIMIT per
       visitor, then VIRUSTOTAL_SITE_MINUTE_LIMIT and
       VIRUSTOTAL_SITE_DAILY_LIMIT for everyone together. Over -> 429 with
       Retry-After.
    6. lookup(): never raises, waits at most 10 s.

PRIVACY: nothing is logged; answers are kept in memory for one hour.
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.client_ip import client_key
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.core.user_keys import visitor_key
from app.services.security import virustotal
from app.services.security.virustotal import VirusTotalResult

router = APIRouter(tags=["security"])

_settings = get_settings()
visitor_limiter = RateLimiter(_settings.virustotal_rate_limit, client_key)
site_minute_limiter = RateLimiter(_settings.virustotal_site_minute_limit, lambda _request: "whole-site")
site_daily_limiter = RateLimiter(_settings.virustotal_site_daily_limit, lambda _request: "whole-site")


class VirusTotalRequest(BaseModel):
    # Lower-case hex only, exactly 64: anything else is refused with 422.
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class VirusTotalAvailability(BaseModel):
    available: bool


@router.get("/virustotal/available", response_model=VirusTotalAvailability)
async def virustotal_available() -> VirusTotalAvailability:
    """Whether the button can work here (a key is set). Says nothing about the key."""
    return VirusTotalAvailability(available=virustotal.is_available())


def _check_limit(limiter: RateLimiter, request: Request, message: str) -> None:
    allowed, retry_after = limiter.allow(request)
    if not allowed:
        raise HTTPException(status_code=429, detail=message, headers={"Retry-After": str(retry_after)})


@router.post("/virustotal", response_model=VirusTotalResult)
async def virustotal_check(request: Request, body: VirusTotalRequest) -> VirusTotalResult:
    if not virustotal.is_available():
        return await virustotal.lookup(body.sha256)            # status "disabled", sends nothing
    kept = virustotal.cached(body.sha256)
    if kept:
        return kept
    _check_limit(visitor_limiter, request,
                 "You checked many files on VirusTotal in a short while. Please wait a minute and try again.")
    if visitor_key("virustotal"):
        # The visitor's own key: their own VirusTotal quota, not the site's.
        return await virustotal.lookup(body.sha256)
    _check_limit(site_minute_limiter, request,
                 "VirusTotal's free service allows only a few checks a minute for this site. "
                 "Please try again in a minute.")
    _check_limit(site_daily_limiter, request,
                 "The VirusTotal check has reached today's limit for this site. Please try again tomorrow.")
    return await virustotal.lookup(body.sha256)
