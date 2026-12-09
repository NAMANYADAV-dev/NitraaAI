"""
nominatim.py  -  Phase 5: turn a GPS position into an address, with
OpenStreetMap Nominatim ("reverse geocoding").

WHAT IT DOES:
    `await lookup_address(31.620167, 74.875)` returns an AddressResult like
        place_name   "Harmandir Sahib"
        city         "Amritsar"
        state        "Punjab"
        country      "India"
        display_name "Harmandir Sahib, ..., Amritsar, Punjab, 143006, India"
    or a status saying why there is no address.

STATUS:
    found        an address came back
    not_found    Nominatim answered, but there is no address there (open sea)
    unavailable  slow (over 5 s), down, rate-limited or a bad answer
    disabled     the site owner switched it off (ADDRESS_LOOKUP_ENABLED=false)
    It never raises: the analysis must never fail because of an address.

PRIVACY (the coordinates leave our server):
    - Only the position is sent, ROUNDED to 3 decimals (about 100 m), never
      the image. The result says what was sent (`sent_latitude/longitude`),
      so the website can tell the user.
    - The call is made by our backend, so OpenStreetMap never sees the
      user's own IP address.
    - ADDRESS_LOOKUP_ENABLED=false turns it off completely.

NOMINATIM'S USAGE RULES (https://operations.osmfoundation.org/policies/nominatim/):
    - At most 1 request a second: one shared lock spaces our calls 1.1 s
      apart. (One lock per server process; run one process, or use your own
      Nominatim, when traffic grows.)
    - A User-Agent naming the app: settings.nominatim_user_agent.
    - Keep results: answers are cached by rounded position, so a photo
      uploaded twice is looked up once. PRIVACY: only the rounded position
      and its address are kept - never the photo, file name or visitor -
      in memory, for at most CACHE_TTL_S (1 hour) and 1,000 places. The
      privacy page (frontend/src/app/privacy/page.tsx) promises this.
    - Show "(c) OpenStreetMap contributors": `attribution` in the result.
    - Light use only: for a busy site, set NOMINATIM_URL to your own server.

UNTRUSTED ANSWER:
    The answer comes from the internet: every text is checked to be text,
    cut to a sane length, and the country code must be two letters.
"""

import asyncio
import re
import time
from collections import OrderedDict
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from app.core.config import get_settings

ROUND_TO = 3                  # decimals sent: 0.001 degrees = about 110 m
TIMEOUT_S = 5.0               # whole lookup, waiting for our turn included
MIN_GAP_S = 1.1               # between two requests (the rule is 1 a second)
CACHE_SIZE = 1000
CACHE_TTL_S = 3600.0          # a kept address is forgotten after 1 hour
MAX_TEXT = 200                # longest name kept from the answer
MAX_DISPLAY = 400             # longest full address kept
ATTRIBUTION = "© OpenStreetMap contributors"
LICENSE_URL = "https://www.openstreetmap.org/copyright"

Status = Literal["found", "not_found", "unavailable", "disabled"]


class AddressResult(BaseModel):
    """The address for a GPS position, or why there is none."""

    status: Status
    place_name: str | None = None        # the thing at that spot: "Harmandir Sahib", or the road
    road: str | None = None
    suburb: str | None = None
    city: str | None = None              # city, town or village
    state: str | None = None
    postcode: str | None = None
    country: str | None = None
    country_code: str | None = None      # "IN"
    display_name: str | None = None      # the full address in one line
    osm_url: str | None = None           # the OpenStreetMap page of that place
    # What actually left our server (rounded), for the privacy note.
    sent_latitude: float | None = None
    sent_longitude: float | None = None
    source: str = "OpenStreetMap Nominatim"
    attribution: str = ATTRIBUTION
    license_url: str = LICENSE_URL


# ---------------------------------------------------------------------------
# Cache and the 1-request-a-second spacing (shared by all uploads)
# ---------------------------------------------------------------------------
_cache: "OrderedDict[tuple[float, float], tuple[float, AddressResult]]" = OrderedDict()   # key -> (kept at, result)
_locks: dict[int, asyncio.Lock] = {}
_last_request = 0.0
# How requests travel when no client is passed. None = the real internet.
# Tests put a fake server here (see tests/conftest.py), so no test can ever
# reach OpenStreetMap.
_transport: httpx.AsyncBaseTransport | None = None


def _lock() -> asyncio.Lock:
    """One lock per event loop (tests run several loops; the server runs one)."""
    loop_id = id(asyncio.get_running_loop())
    if loop_id not in _locks:
        _locks.clear()
        _locks[loop_id] = asyncio.Lock()
    return _locks[loop_id]


def clear_cache() -> None:
    """Forget every kept answer (used by tests)."""
    global _last_request
    _cache.clear()
    _last_request = 0.0


def _forget_old() -> None:
    """Drop answers kept longer than CACHE_TTL_S. Entries are in the order
    they were kept, so the old ones are at the front."""
    now = time.monotonic()
    while _cache:
        kept_at, _ = next(iter(_cache.values()))
        if now - kept_at <= CACHE_TTL_S:
            break
        _cache.popitem(last=False)


def _remember(key: tuple[float, float], result: AddressResult) -> None:
    _cache.pop(key, None)
    _cache[key] = (time.monotonic(), result)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)          # drop the oldest


# ---------------------------------------------------------------------------
# Reading the answer (untrusted)
# ---------------------------------------------------------------------------
def _clip(value: Any, limit: int = MAX_TEXT) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())          # no newlines or runs of spaces
    return value[:limit] or None


def _parse(answer: Any, lat: float, lon: float) -> AddressResult:
    sent = {"sent_latitude": lat, "sent_longitude": lon}
    if not isinstance(answer, dict):
        return AddressResult(status="unavailable", **sent)
    if "error" in answer:                    # e.g. {"error": "Unable to geocode"} over the sea
        return AddressResult(status="not_found", **sent)
    address = answer.get("address") if isinstance(answer.get("address"), dict) else {}

    def pick(*names: str) -> str | None:
        return next((v for v in (_clip(address.get(n)) for n in names) if v), None)

    code = _clip(address.get("country_code"), 2)
    osm_type, osm_id = answer.get("osm_type"), answer.get("osm_id")
    result = AddressResult(
        status="found",
        place_name=_clip(answer.get("name")) or pick("amenity", "tourism", "historic", "building", "shop", "road"),
        road=pick("road", "pedestrian", "footway"),
        suburb=pick("suburb", "neighbourhood", "quarter"),
        city=pick("city", "town", "village", "hamlet", "municipality"),
        state=pick("state", "region", "province"),
        postcode=pick("postcode"),
        country=pick("country"),
        country_code=code.upper() if code and re.fullmatch(r"[A-Za-z]{2}", code) else None,
        display_name=_clip(answer.get("display_name"), MAX_DISPLAY),
        osm_url=(
            f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
            if osm_type in ("node", "way", "relation") and isinstance(osm_id, int) and osm_id > 0
            else None
        ),
        **sent,
    )
    if not (result.display_name or result.city or result.country):
        return AddressResult(status="not_found", **sent)
    return result


# ---------------------------------------------------------------------------
# The lookup
# ---------------------------------------------------------------------------
async def _ask(lat: float, lon: float, client: httpx.AsyncClient | None) -> AddressResult:
    global _last_request
    settings = get_settings()
    params = {
        "format": "jsonv2",
        "lat": f"{lat:.{ROUND_TO}f}",
        "lon": f"{lon:.{ROUND_TO}f}",
        "zoom": 18,                          # building level
        "addressdetails": 1,
        "accept-language": "en",
    }
    url = settings.nominatim_url.rstrip("/") + "/reverse"
    headers = {"User-Agent": settings.nominatim_user_agent}

    async with _lock():                      # one request at a time, 1.1 s apart
        wait = MIN_GAP_S - (time.monotonic() - _last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request = time.monotonic()
        if client is None:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as own:
                response = await own.get(url, params=params, headers=headers)
        else:
            response = await client.get(url, params=params, headers=headers)

    if response.status_code != 200:          # 429 too many, 5xx down, ...
        return AddressResult(status="unavailable", sent_latitude=lat, sent_longitude=lon)
    return _parse(response.json(), lat, lon)


async def lookup_address(latitude: float, longitude: float, client: httpx.AsyncClient | None = None) -> AddressResult:
    """The address at a GPS position. Never raises. `client` is for tests."""
    if not get_settings().address_lookup_enabled:
        return AddressResult(status="disabled")
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return AddressResult(status="not_found")

    key = (round(latitude, ROUND_TO), round(longitude, ROUND_TO))
    _forget_old()
    if key in _cache:
        return _cache[key][1].model_copy()

    try:
        result = await asyncio.wait_for(_ask(*key, client), TIMEOUT_S)
    except (asyncio.TimeoutError, httpx.HTTPError, ValueError):     # slow, network error, not JSON
        return AddressResult(status="unavailable", sent_latitude=key[0], sent_longitude=key[1])

    if result.status in ("found", "not_found"):    # failures are not kept: try again next time
        _remember(key, result)
    return result.model_copy()
