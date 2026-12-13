"""
wikipedia.py  -  a short Wikipedia summary of the AI-guessed place.

WHAT IT DOES:
    After "Ask AI where this is" names a place, this finds the English
    Wikipedia article about it and keeps its first few sentences, its title,
    its link and (when the article has one) the position Wikipedia gives the
    place. One request to the Wikipedia API does all of it:
        generator=search   the best articles for "place name + city"
        prop=extracts      the first sentences as plain text
        prop=coordinates   the article's own position, if any
        prop=pageprops     to skip "may refer to" (disambiguation) pages

WHAT IS SENT (privacy):
    ONLY the guessed place name and city, cleaned of search syntax, never the
    photo, its GPS or anything about the visitor. The AI's estimated position
    stays on our server: it is used only to say how far Wikipedia's position
    for the article is from the AI's (a wrong article is often far away).

WIKIMEDIA'S RULES (the same as place_photos.py): a User-Agent naming the
app with WIKIMEDIA_CONTACT (empty = disabled), one request at a time
MIN_GAP_S apart, answers kept for a day.

UNTRUSTED ANSWER:
    Text is made plain and cut to MAX_SUMMARY characters at a sentence end;
    the link must be https on en.wikipedia.org; positions must be on the
    globe. Anything odd is skipped. Never raises.
"""

import asyncio
import math
import re
import time
from collections import OrderedDict
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.location.place_photos import _clean_text, _query

TIMEOUT_S = 6.0
MIN_GAP_S = 0.25              # between two requests: under 5 a second
CANDIDATES = 3                # articles asked for; the best usable one is kept
SENTENCES = 3
MAX_SUMMARY = 700
MAX_TITLE = 150
FAR_KM = 50.0                 # article this far from the AI's guess: probably another place
CACHE_SIZE = 500
CACHE_TTL_S = 24 * 3600.0
PAGE_HOST = "en.wikipedia.org"
NOTE = "About the place the AI guessed, from Wikipedia. It describes that place, not your photo."

Status = Literal["found", "none", "unavailable", "disabled", "skipped"]


class PlaceSummary(BaseModel):
    """A Wikipedia summary of a guessed place, or why there is none."""

    status: Status
    title: str | None = None            # "Golden Temple"
    summary: str | None = None          # first sentences, plain text
    page_url: str | None = None         # https://en.wikipedia.org/wiki/...
    latitude: float | None = None       # Wikipedia's position for the article
    longitude: float | None = None
    distance_km: float | None = None    # from the AI's estimated position
    far_from_guess: bool = False        # distance_km > FAR_KM: maybe another place
    query: str | None = None            # what was sent: "Golden Temple Amritsar"
    note: str = NOTE
    source: str = "Wikipedia"
    license: str = "CC BY-SA 4.0"
    license_url: str = "https://creativecommons.org/licenses/by-sa/4.0/"


# ---------------------------------------------------------------------------
# Kept answers and the request spacing
# ---------------------------------------------------------------------------
_cache: "OrderedDict[str, tuple[float, PlaceSummary]]" = OrderedDict()
_locks: dict[int, asyncio.Lock] = {}
_last_request = 0.0
# How requests travel when no client is passed. None = the real internet.
# Tests put a fake server here (tests/conftest.py).
_transport: httpx.AsyncBaseTransport | None = None


def _lock() -> asyncio.Lock:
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


def _recall(key: str) -> PlaceSummary | None:
    entry = _cache.get(key)
    if entry is None:
        return None
    kept_at, result = entry
    if time.monotonic() - kept_at > CACHE_TTL_S:
        del _cache[key]
        return None
    _cache.move_to_end(key)
    return result.model_copy(deep=True)


def _remember(key: str, result: PlaceSummary) -> None:
    _cache.pop(key, None)
    _cache[key] = (time.monotonic(), result.model_copy(deep=True))
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)


def _user_agent() -> str | None:
    settings = get_settings()
    if not settings.wikipedia_enabled:
        return None
    contact = settings.wikimedia_contact.strip()
    if not contact or len(contact) > 200 or not contact.isprintable():
        return None
    return f"NetraAI-PlaceSummary/0.1 ({contact}) httpx/{httpx.__version__}"


def is_available() -> bool:
    return _user_agent() is not None


# ---------------------------------------------------------------------------
# Reading the answer
# ---------------------------------------------------------------------------
def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine), in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(a)))


# "( EYE-fəl; French: Tour Eiffel [tuʁ ɛfɛl] )": pronunciation and spelling
# notes, unreadable without Wikipedia's formatting.
PRONUNCIATION = re.compile(r"\s*\([^()]*[\[;/][^()]*\)")


def _cut(text: str) -> str:
    """At most MAX_SUMMARY characters, ending at a sentence when possible."""
    if len(text) <= MAX_SUMMARY:
        return text
    head = text[:MAX_SUMMARY]
    end = head.rfind(". ")
    return head[: end + 1] if end > MAX_SUMMARY // 3 else head.rstrip() + "…"


def _page_url(url: Any) -> str | None:
    if not isinstance(url, str) or len(url) > 2000:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != PAGE_HOST or parts.username or parts.port:
        return None
    return url


def _position(page: dict) -> tuple[float, float] | None:
    coords = page.get("coordinates")
    if not isinstance(coords, list) or not coords or not isinstance(coords[0], dict):
        return None
    lat, lon = coords[0].get("lat"), coords[0].get("lon")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (lat, lon)):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return float(lat), float(lon)


def _pick(answer: Any) -> dict | None | Literal[False]:
    """The best usable article; None when there is none; False when the
    answer has the wrong shape."""
    if not isinstance(answer, dict) or "error" in answer:
        return False
    query = answer.get("query")
    if query is None:
        return None                          # Wikipedia found nothing
    pages = query.get("pages") if isinstance(query, dict) else None
    if not isinstance(pages, list):
        return False
    pages = sorted(
        (p for p in pages if isinstance(p, dict)),
        key=lambda p: p["index"] if isinstance(p.get("index"), int) else 99,
    )
    for page in pages:
        props = page.get("pageprops")
        if isinstance(props, dict) and "disambiguation" in props:
            continue                         # "Golden Temple may refer to:"
        if page.get("ns") not in (0, None):
            continue
        title = _clean_text(page.get("title"), MAX_TITLE)
        summary = _clean_text(page.get("extract"), 5000)
        if summary:
            summary = _clean_text(PRONUNCIATION.sub("", summary), 5000)
        url = _page_url(page.get("fullurl"))
        if title and summary and url and len(summary) >= 40:
            return {"title": title, "summary": _cut(summary), "page_url": url, "position": _position(page)}
    return None


# ---------------------------------------------------------------------------
# Asking Wikipedia
# ---------------------------------------------------------------------------
PARAMS = {
    "action": "query",
    "format": "json",
    "formatversion": "2",
    "generator": "search",
    "gsrnamespace": "0",
    "gsrlimit": str(CANDIDATES),
    "prop": "extracts|info|pageprops|coordinates",
    "exintro": "1",
    "explaintext": "1",
    "exsentences": str(SENTENCES),
    "exlimit": str(CANDIDATES),
    "inprop": "url",
    "ppprop": "disambiguation",
    "redirects": "1",
}


async def _ask(query: str, user_agent: str, client: httpx.AsyncClient | None) -> Any:
    global _last_request
    url = get_settings().wikipedia_api_url
    params = {**PARAMS, "gsrsearch": query}
    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    async with _lock():
        wait = MIN_GAP_S - (time.monotonic() - _last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request = time.monotonic()
        if client is None:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as own:
                response = await own.get(url, params=params, headers=headers)
        else:
            response = await client.get(url, params=params, headers=headers)
    if response.status_code != 200:
        return False
    return response.json()


async def find_place_summary(
    place_name: str | None,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> PlaceSummary:
    """A Wikipedia summary of the guessed place. Only the name and city are
    sent; the position is used here for the distance. Never raises."""
    user_agent = _user_agent()
    if user_agent is None:
        return PlaceSummary(status="disabled")
    query = _query(place_name, city)
    if not query:
        return PlaceSummary(status="skipped")

    key = query.lower()
    found = _recall(key)
    if found is None:
        try:
            answer = await asyncio.wait_for(_ask(query, user_agent, client), TIMEOUT_S)
        except (asyncio.TimeoutError, httpx.HTTPError, ValueError):
            return PlaceSummary(status="unavailable", query=query)
        article = _pick(answer) if answer is not False else False
        if article is False:
            return PlaceSummary(status="unavailable", query=query)
        if article is None:
            found = PlaceSummary(status="none", query=query)
        else:
            position = article["position"]
            found = PlaceSummary(
                status="found", query=query, title=article["title"], summary=article["summary"],
                page_url=article["page_url"],
                latitude=position[0] if position else None, longitude=position[1] if position else None,
            )
        _remember(key, found)                # the distance is worked out per guess, below

    if (
        found.latitude is not None and found.longitude is not None
        and isinstance(latitude, (int, float)) and isinstance(longitude, (int, float))
        and -90 <= latitude <= 90 and -180 <= longitude <= 180
    ):
        km = distance_km(latitude, longitude, found.latitude, found.longitude)
        found.distance_km = round(km, 1)
        found.far_from_guess = km > FAR_KM
    return found
