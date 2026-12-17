"""
virustotal.py  -  Phase 4: "has VirusTotal seen this exact file?"

WHAT IT DOES:
    `lookup(sha256)` asks VirusTotal (a Google service that collects the
    verdicts of ~70 antivirus programs) about ONE file fingerprint and
    returns a VirusTotalResult:
        found          VirusTotal knows the file: how many antivirus
                       programs call it malicious / suspicious / harmless,
                       its type, when it was first seen, a report link
        not_found      nobody has uploaded this exact file there (normal
                       for a personal photo; says nothing about safety)
        disabled       no key set, or switched off: nothing was sent
        bad_key        VirusTotal refused the key
        limit          VirusTotal's own quota for the key is used up
        unavailable    VirusTotal slow, down or answering nonsense
    It NEVER raises: every problem becomes a status the website can show.

PRIVACY (frontend/src/app/privacy/page.tsx promises this):
    - ONLY the SHA-256 (64 hex characters) is sent, never the file, its
      name or anything about the visitor. The route refuses anything that is
      not exactly a SHA-256.
    - Only when the visitor presses "Check on VirusTotal" (the route is
      never called by the analysis itself).
    - Answers are kept IN MEMORY for at most CACHE_TTL_S (1 hour), at most
      CACHE_MAX hashes, so the same file is not asked twice. Gone on restart.

THE FREE (PUBLIC) API, from VirusTotal's docs (checked 2026-12-12):
    "limited to 500 requests per day and a rate of 4 requests per minute",
    and it "must not be used in commercial products or services". The
    route enforces both numbers for the whole site (api/routes/virustotal.py).

SAFETY:
    Everything VirusTotal returns is untrusted: only numbers, dates and a
    short type text are kept, capped in length, and shown as plain text.
    No redirects are followed; the request waits at most TIMEOUT_S.
"""

import re
import time
from collections import OrderedDict
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.user_keys import KeyChoice, choose

API_URL = "https://www.virustotal.com/api/v3/files/{sha256}"
REPORT_URL = "https://www.virustotal.com/gui/file/{sha256}"
TIMEOUT_S = 10.0
CACHE_TTL_S = 3600.0
CACHE_MAX = 1000
MAX_TEXT = 100                     # longest text kept from VirusTotal

SHA256 = re.compile(r"^[0-9a-f]{64}$")

# Tests put a fake server here (httpx.MockTransport); None = the internet.
_transport: httpx.AsyncBaseTransport | None = None
_cache: "OrderedDict[str, tuple[float, VirusTotalResult]]" = OrderedDict()


class VirusTotalResult(BaseModel):
    """What VirusTotal said about one fingerprint."""

    status: str                    # found / not_found / disabled / bad_key / limit / unavailable
    sha256: str
    malicious: int = 0             # antivirus programs that call it malicious
    suspicious: int = 0
    harmless: int = 0
    undetected: int = 0
    engines: int = 0               # programs that gave an answer (the four above)
    type_description: str = ""     # e.g. "JPEG", "Win32 EXE"
    first_seen: str | None = None  # ISO date, when VirusTotal first got the file
    last_analysis: str | None = None
    report_url: str = ""           # VirusTotal's page for the file
    message: str = ""              # one plain sentence for the website
    cached: bool = False           # True = answered from the 1-hour memory


def is_available() -> bool:
    """A key (the visitor's own or the site's) is there and the check is
    switched on. Says nothing about whether the key works."""
    return get_settings().virustotal_enabled and _key() is not None


def _key() -> KeyChoice | None:
    return choose("virustotal", get_settings().virustotal_api_key.get_secret_value())


def is_sha256(value: str) -> bool:
    return bool(SHA256.match(value))


def clear_cache() -> None:
    _cache.clear()


def _date(value: object) -> str | None:
    """VirusTotal's UTC timestamp (seconds) as an ISO date, or None."""
    if not isinstance(value, int) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, UTC).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _count(stats: dict, key: str) -> int:
    value = stats.get(key, 0)
    return value if isinstance(value, int) and 0 <= value < 1000 else 0


def _found(sha256: str, body: object) -> VirusTotalResult:
    """Turn VirusTotal's file object into our result (only safe fields)."""
    data = body.get("data") if isinstance(body, dict) else None
    attributes = data.get("attributes") if isinstance(data, dict) else None
    if not isinstance(attributes, dict):
        attributes = {}                    # any odd shape: an empty answer, never a crash
    stats = attributes.get("last_analysis_stats", {})
    stats = stats if isinstance(stats, dict) else {}
    result = VirusTotalResult(
        status="found",
        sha256=sha256,
        malicious=_count(stats, "malicious"),
        suspicious=_count(stats, "suspicious"),
        harmless=_count(stats, "harmless"),
        undetected=_count(stats, "undetected"),
        type_description=str(attributes.get("type_description") or "")[:MAX_TEXT],
        first_seen=_date(attributes.get("first_submission_date")),
        last_analysis=_date(attributes.get("last_analysis_date")),
        report_url=REPORT_URL.format(sha256=sha256),
    )
    result.engines = result.malicious + result.suspicious + result.harmless + result.undetected
    if result.malicious:
        result.message = (f"{result.malicious} of {result.engines} antivirus programs call this exact file "
                          "malicious. Do not open or run it.")
    elif result.suspicious:
        result.message = (f"No antivirus program calls it malicious, but {result.suspicious} of "
                          f"{result.engines} call it suspicious.")
    else:
        result.message = (f"VirusTotal knows this exact file and none of {result.engines} antivirus programs "
                          "flag it.")
    return result


def _status(sha256: str, status: str, message: str) -> VirusTotalResult:
    return VirusTotalResult(status=status, sha256=sha256, message=message,
                            report_url=REPORT_URL.format(sha256=sha256) if status == "not_found" else "")


def _from_cache(sha256: str) -> VirusTotalResult | None:
    now = time.monotonic()
    while _cache:                                    # oldest first: drop expired ones
        kept_at, _ = next(iter(_cache.values()))
        if now - kept_at <= CACHE_TTL_S:
            break
        _cache.popitem(last=False)
    if sha256 in _cache:
        return _cache[sha256][1].model_copy(update={"cached": True})
    return None


def cached(sha256: str) -> VirusTotalResult | None:
    """A kept answer for this fingerprint, if any (the route serves these
    without counting them against the limits)."""
    return _from_cache(sha256)


async def lookup(sha256: str) -> VirusTotalResult:
    """Ask VirusTotal about one SHA-256. Never raises."""
    sha256 = sha256.strip().lower()
    if not is_sha256(sha256):
        return _status(sha256[:64], "unavailable", "That is not a SHA-256 fingerprint.")
    if not is_available():
        return _status(sha256, "disabled", "The VirusTotal check is not set up on this server.")
    kept = _from_cache(sha256)
    if kept:
        return kept

    chosen = _key()
    if chosen is None:                         # is_available() said yes, so only in a race
        return _status(sha256, "disabled", "The VirusTotal check is not set up on this server.")
    key = chosen.key
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as client:
            response = await client.get(API_URL.format(sha256=sha256),
                                        headers={"x-apikey": key, "accept": "application/json"})
    except httpx.HTTPError:
        return _status(sha256, "unavailable", "VirusTotal could not be reached. Please try again later.")

    if response.status_code == 200:
        try:
            result = _found(sha256, response.json())
        except ValueError:
            return _status(sha256, "unavailable", "VirusTotal sent an answer we could not read.")
    elif response.status_code == 404:
        result = _status(sha256, "not_found",
                         "VirusTotal has never seen this exact file. That is normal for a personal photo: it "
                         "only means nobody uploaded it there, not that it is safe or unsafe.")
    elif response.status_code in (401, 403):
        if chosen.is_visitor:
            return _status(sha256, "bad_key", "VirusTotal refused your own key. Check it in Settings.")
        return _status(sha256, "bad_key", "VirusTotal refused this server's key. The site owner needs to check it.")
    elif response.status_code == 429:
        if chosen.is_visitor:
            return _status(sha256, "limit", "Your own VirusTotal key has used up its limit. Please try again later.")
        return _status(sha256, "limit", "VirusTotal's free limit for this site is used up. Please try again later.")
    else:
        return _status(sha256, "unavailable", "VirusTotal is not answering properly. Please try again later.")

    # Keep only real answers (found / not found), never errors.
    _cache[sha256] = (time.monotonic(), result)
    while len(_cache) > CACHE_MAX:
        _cache.popitem(last=False)
    return result
