"""
place_photos.py  -  photos of the place the AI guessed, from Wikimedia Commons.

WHAT IT DOES:
    After "Ask AI where this is" (gemini.py) names a place, this finds 2-3
    freely licensed photos of that place, so the user can compare them with
    their own picture:
        await find_place_photos("Golden Temple", "Amritsar", 31.62, 74.876)
    returns a PlacePhotos with up to MAX_PHOTOS photos (thumbnail, page,
    author, licence), or a status saying why there are none.

HOW IT SEARCHES (Wikimedia Commons Action API, free, no key):
    1. By position, when the AI gave one: files taken within RADIUS_M of
       the AI's ESTIMATED position (generator=geosearch).
    2. Otherwise, or when that finds nothing usable: a text search for the
       place name + city (generator=search), best match first.
    Only real photos are kept: JPEG / PNG / WebP, not maps, logos, flags or
    diagrams, with a thumbnail on Wikimedia's own image hosts.

THUMBNAIL LINKS (fixed 2026-12-17):
    The API now hands out thumbnails on thumb.wikimedia.org, which answers
    visitors' browsers with "429 Too Many Requests" - the photos stayed
    blank. The same file path on upload.wikimedia.org loads, so every
    thumb.wikimedia.org link is moved there, and the "?utm_..." tracking
    part Wikimedia adds is dropped (it only tells them where the click
    came from).

STATUS:
    found        at least one photo
    none         Wikimedia answered, but no usable photo ("No photos found")
    unavailable  slow, down, blocked or a bad answer
    disabled     switched off, or no WIKIMEDIA_CONTACT set (see below)
    skipped      nothing to search with (no place name and no position)
    It never raises.

PRIVACY:
    Only the AI's guessed place name / city / country, or its ESTIMATED
    position rounded to about 100 m, is sent - never the user's photo,
    its GPS, its file name or anything about the visitor. The call is made
    by our server, so Wikimedia does not see the visitor's IP address here.
    (Their browser does load the thumbnails from Wikimedia's image hosts,
    which the privacy page must say.)

WIKIMEDIA'S RULES (wikitech.wikimedia.org/wiki/Robot_policy and the
Wikimedia Foundation User-Agent Policy):
    - A User-Agent naming the app WITH contact info (a project URL or an
      email). Generic agents get "403 Please respect our robot policy".
      So the site owner must set WIKIMEDIA_CONTACT; empty = disabled.
    - One request at a time, under 5 a second: one shared lock spaces our
      calls MIN_GAP_S apart.
    - Prefer standard thumbnail sizes: THUMB_WIDTH is one of them.
    - Keep results: answers are cached (CACHE_TTL_S, CACHE_SIZE). Only the
      search (name or rounded position) and the photo links are kept.
    - Show who made each photo and its licence: `author`, `license`,
      `license_url` and the file page link go with every photo.

UNTRUSTED ANSWER:
    Everything that comes back is checked: links must be https on
    Wikimedia's own hosts, HTML is removed from author names, texts are cut
    to a sane length, and anything odd is skipped.
"""

import asyncio
import html
import re
import time
import unicodedata
from collections import OrderedDict
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings

MAX_PHOTOS = 3
RADIUS_M = 1000               # around the AI's estimated position
ROUND_TO = 3                  # decimals sent: about 110 m
TIMEOUT_S = 6.0               # whole search, both tries and waiting included
MIN_GAP_S = 0.25              # between two requests: under 5 a second
THUMB_WIDTH = 500             # a standard Wikimedia thumbnail width
MIN_SIDE = 200                # smaller originals are icons, not photos
CANDIDATES = 20               # files asked for per search, before filtering
MAX_QUERY = 100
MAX_TITLE = 120
MAX_AUTHOR = 120
MAX_LICENSE = 60
CACHE_SIZE = 500
CACHE_TTL_S = 24 * 3600.0     # a kept answer is forgotten after one day
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
# Wikimedia's image hosts. The API may answer with either; links to
# thumb.* are moved to upload.* (see THUMBNAIL LINKS above).
THUMB_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")
SERVE_HOST = "upload.wikimedia.org"
PAGE_HOST = "commons.wikimedia.org"
# Words in a file name that mean "not a photo of the place".
NOT_A_PHOTO = re.compile(
    r"\b(map|maps|locator|location map|logo|flag|coat of arms|emblem|seal|diagram|plan|chart|icon|svg)\b",
    re.IGNORECASE,
)
NOTE = "Photos of the place the AI guessed, from Wikimedia Commons. They show that place, not where your photo was taken."

Status = Literal["found", "none", "unavailable", "disabled", "skipped"]


class PlacePhoto(BaseModel):
    """One photo from Wikimedia Commons, with what its licence asks us to show."""

    title: str                     # "Golden Temple at night" (from the file name)
    thumb_url: str                 # always https://upload.wikimedia.org/... (see _served_thumb)
    thumb_width: int | None = None
    thumb_height: int | None = None
    page_url: str                  # the file's page on commons.wikimedia.org
    author: str | None = None      # plain text, HTML removed
    license: str | None = None     # "CC BY-SA 4.0"
    license_url: str | None = None


class PlacePhotos(BaseModel):
    """Photos of a guessed place, or why there are none."""

    status: Status
    photos: list[PlacePhoto] = Field(default_factory=list)
    searched_by: Literal["position", "name"] | None = None
    query: str | None = None       # what was sent: the name, or "31.620,74.877"
    note: str = NOTE
    source: str = "Wikimedia Commons"


# ---------------------------------------------------------------------------
# Kept answers and the request spacing (shared by all visitors, in memory)
# ---------------------------------------------------------------------------
_cache: "OrderedDict[tuple, tuple[float, PlacePhotos]]" = OrderedDict()
_locks: dict[int, asyncio.Lock] = {}
_last_request = 0.0
# How requests travel when no client is passed. None = the real internet.
# Tests put a fake server here (tests/conftest.py), so no test reaches Wikimedia.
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


def _recall(key: tuple) -> PlacePhotos | None:
    entry = _cache.get(key)
    if entry is None:
        return None
    kept_at, result = entry
    if time.monotonic() - kept_at > CACHE_TTL_S:
        del _cache[key]
        return None
    _cache.move_to_end(key)
    return result.model_copy(deep=True)


def _remember(key: tuple, result: PlacePhotos) -> None:
    _cache.pop(key, None)
    _cache[key] = (time.monotonic(), result.model_copy(deep=True))
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def _user_agent() -> str | None:
    """Our User-Agent with the owner's contact, or None if there is none
    (or it holds anything that could break a header)."""
    settings = get_settings()
    if not settings.place_photos_enabled:
        return None
    contact = settings.wikimedia_contact.strip()
    if not contact or len(contact) > 200 or not contact.isprintable():
        return None
    return f"NetraAI-PlacePhotos/0.1 ({contact}) httpx/{httpx.__version__}"


def is_available() -> bool:
    """True when place photos can be searched (switched on, contact set)."""
    return _user_agent() is not None


# ---------------------------------------------------------------------------
# Cleaning (the input comes from an AI, the answer from the internet)
# ---------------------------------------------------------------------------
def _clean_text(value: Any, limit: int) -> str | None:
    """Plain one-line text: control characters become spaces, cut short."""
    if not isinstance(value, str):
        return None
    value = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in value)
    value = " ".join(value.split())
    return value[:limit].strip() or None


def _query(place_name: str | None, city: str | None) -> str | None:
    """The text search: the place and its city, without search syntax."""
    parts: list[str] = []
    for part in (place_name, city):
        text = _clean_text(part, MAX_QUERY)
        if text:
            # Letters (with their vowel signs, so Hindi and Punjabi names
            # stay whole), digits and spaces only: no "insource:", quotes, "-".
            text = " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())
            if text and text.lower() not in " ".join(parts).lower():
                parts.append(text)
    query = " ".join(parts)[:MAX_QUERY].strip()
    return query or None


def _strip_html(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = _clean_text(html.unescape(re.sub(r"<[^>]*>", " ", value)), MAX_AUTHOR)
    # Wikimedia's HTML sometimes holds the same words twice ("Unknown author
    # Unknown author"): keep one.
    if text:
        words = text.split(" ")
        half = len(words) // 2
        if len(words) % 2 == 0 and half and words[:half] == words[half:]:
            text = " ".join(words[:half])
    return text


def _https_on(url: Any, host: str) -> str | None:
    """`url` only if it is https on exactly `host`."""
    if not isinstance(url, str) or len(url) > 2000:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host or parts.username or parts.port:
        return None
    return url


def _served_thumb(url: str) -> str:
    """The thumbnail link browsers can load: on upload.wikimedia.org, without
    the "?utm_..." tracking query. The file path stays exactly the same."""
    parts = urlsplit(url)
    return urlunsplit(("https", SERVE_HOST, parts.path, "", ""))


def _https_any(url: Any) -> str | None:
    """Any https link (licence pages live on creativecommons.org etc.)."""
    if not isinstance(url, str) or len(url) > 500:
        return None
    parts = urlsplit(url)
    return url if parts.scheme == "https" and parts.hostname and not parts.username else None


def _meta(info: dict, name: str) -> Any:
    entry = (info.get("extmetadata") or {}).get(name)
    return entry.get("value") if isinstance(entry, dict) else None


def _title(raw: Any) -> str | None:
    """'File:Golden_Temple_at_night.jpg' -> 'Golden Temple at night'."""
    if not isinstance(raw, str):
        return None
    name = raw.split(":", 1)[1] if ":" in raw else raw
    name = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name).replace("_", " ")
    return _clean_text(name, MAX_TITLE)


def _photo(page: Any) -> PlacePhoto | None:
    """One result page as a PlacePhoto, or None if it is not a usable photo."""
    if not isinstance(page, dict):
        return None
    infos = page.get("imageinfo")
    if not isinstance(infos, list) or not infos or not isinstance(infos[0], dict):
        return None
    info = infos[0]
    title = _title(page.get("title"))
    if not title or NOT_A_PHOTO.search(title) or info.get("mime") not in PHOTO_TYPES:
        return None
    width, height = info.get("width"), info.get("height")
    if not (isinstance(width, int) and isinstance(height, int) and min(width, height) >= MIN_SIDE):
        return None
    thumb = next((url for host in THUMB_HOSTS if (url := _https_on(info.get("thumburl"), host))), None)
    page_url = _https_on(info.get("descriptionurl"), PAGE_HOST)
    if not thumb or not page_url:
        return None
    tw, th = info.get("thumbwidth"), info.get("thumbheight")
    return PlacePhoto(
        title=title,
        thumb_url=_served_thumb(thumb),
        thumb_width=tw if isinstance(tw, int) and tw > 0 else None,
        thumb_height=th if isinstance(th, int) and th > 0 else None,
        page_url=page_url,
        author=_strip_html(_meta(info, "Artist")),
        license=_clean_text(_meta(info, "LicenseShortName"), MAX_LICENSE),
        license_url=_https_any(_meta(info, "LicenseUrl")),
    )


def _parse(answer: Any) -> list[PlacePhoto] | None:
    """Usable photos, best first; None if the answer has the wrong shape."""
    if not isinstance(answer, dict) or "error" in answer:
        return None
    query = answer.get("query")
    if query is None:
        return []                            # Wikimedia found nothing
    pages = query.get("pages") if isinstance(query, dict) else None
    if not isinstance(pages, list):
        return None
    # A text search ranks its results in "index"; a position search does not.
    pages = sorted(
        (p for p in pages if isinstance(p, dict)),
        key=lambda p: p["index"] if isinstance(p.get("index"), int) else 0,
    )
    photos: list[PlacePhoto] = []
    seen: set[str] = set()
    for page in pages:
        photo = _photo(page)
        if photo and photo.thumb_url not in seen:
            seen.add(photo.thumb_url)
            photos.append(photo)
        if len(photos) == MAX_PHOTOS:
            break
    return photos


# ---------------------------------------------------------------------------
# Asking Wikimedia
# ---------------------------------------------------------------------------
COMMON_PARAMS = {
    "action": "query",
    "format": "json",
    "formatversion": "2",
    "prop": "imageinfo",
    "iiprop": "url|mime|size|extmetadata",
    "iiurlwidth": str(THUMB_WIDTH),
    "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl",
    "iiextmetadatalanguage": "en",
}


async def _get(params: dict, user_agent: str, client: httpx.AsyncClient | None) -> list[PlacePhoto] | None:
    """One request; usable photos, or None when it failed."""
    global _last_request
    url = get_settings().wikimedia_api_url
    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    async with _lock():                      # one at a time, MIN_GAP_S apart
        wait = MIN_GAP_S - (time.monotonic() - _last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request = time.monotonic()
        if client is None:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as own:
                response = await own.get(url, params=params, headers=headers)
        else:
            response = await client.get(url, params=params, headers=headers)
    if response.status_code != 200:          # 403 policy, 429 too many, 5xx down
        return None
    return _parse(response.json())


async def _search(
    query: str | None, position: tuple[float, float] | None, user_agent: str, client: httpx.AsyncClient | None
) -> PlacePhotos:
    if position:
        sent = f"{position[0]:.{ROUND_TO}f},{position[1]:.{ROUND_TO}f}"
        photos = await _get(
            {**COMMON_PARAMS, "generator": "geosearch", "ggscoord": sent.replace(",", "|"),
             "ggsradius": str(RADIUS_M), "ggsnamespace": "6", "ggslimit": str(CANDIDATES)},
            user_agent, client,
        )
        if photos:
            return PlacePhotos(status="found", photos=photos, searched_by="position", query=sent)
        if photos is None and not query:
            return PlacePhotos(status="unavailable", searched_by="position", query=sent)
        if not query:
            return PlacePhotos(status="none", searched_by="position", query=sent)

    photos = await _get(
        {**COMMON_PARAMS, "generator": "search", "gsrsearch": query, "gsrnamespace": "6",
         "gsrlimit": str(CANDIDATES)},
        user_agent, client,
    )
    if photos is None:
        return PlacePhotos(status="unavailable", searched_by="name", query=query)
    return PlacePhotos(status="found" if photos else "none", photos=photos, searched_by="name", query=query)


async def find_place_photos(
    place_name: str | None,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> PlacePhotos:
    """Up to MAX_PHOTOS photos of the guessed place. Never raises.
    `client` is for tests."""
    user_agent = _user_agent()
    if user_agent is None:
        return PlacePhotos(status="disabled")

    query = _query(place_name, city)
    position = None
    if (
        isinstance(latitude, (int, float)) and isinstance(longitude, (int, float))
        and -90 <= latitude <= 90 and -180 <= longitude <= 180
    ):
        position = (round(float(latitude), ROUND_TO), round(float(longitude), ROUND_TO))
    if not query and not position:
        return PlacePhotos(status="skipped")

    key = ("search", query.lower() if query else None, position)
    kept = _recall(key)
    if kept is not None:
        return kept

    try:
        result = await asyncio.wait_for(_search(query, position, user_agent, client), TIMEOUT_S)
    except (asyncio.TimeoutError, httpx.HTTPError, ValueError):     # slow, network, not JSON
        return PlacePhotos(status="unavailable", query=query)

    if result.status in ("found", "none"):    # failures are not kept: try again next time
        _remember(key, result)
    return result.model_copy(deep=True)
