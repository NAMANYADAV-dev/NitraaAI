"""
eol.py  -  Phase 5c: does the phone, and the software version written in
the photo, still get security updates? Facts from endoflife.date.

WHAT IT DOES:
    `await check_support("Apple", "iPhone XR", os_version)` returns a
    SupportInfo with up to two parts:
        device    "iPhone XR: security updates ended 2026-04-22"
        software  "iOS 17: security updates ended 2025-05-13,
                   newest 17.x is 17.7.7, the photo says 17.2.1 (behind)"
    endoflife.date is a free, open, community-checked list of when products
    stop getting updates, with links to each maker's own announcements.

FACTS ONLY, NO GUESSING (the user's rule, 2026-12-13):
    A device is matched ONLY when the photo's model name is exactly a name
    endoflife.date lists ("iPhone 15 Pro", "Pixel 8", "Nokia G22").
    Codes like Samsung's "SM-G991B" or OnePlus's "CPH2449" are NOT turned
    into names: there is no official list for that, so they give "none".
    The software part needs a version the photo itself states (see
    software_version.py); we never guess it.

WHICH LISTS WE READ (endoflife.date "products"):
    Apple iPhone -> iphone   Google Pixel -> pixel     Samsung -> samsung-mobile
    OnePlus      -> oneplus  Nokia / HMD  -> nokia     Fairphone -> fairphone
    iOS -> ios   iPadOS -> ipados   Android -> android

PRIVACY - NOTHING ABOUT THE PHOTO LEAVES OUR SERVER:
    We download a product's WHOLE list (e.g. every iPhone ever made) and
    search it here. endoflife.date only sees "someone asked for the iPhone
    list" - never the model, the version, the photo or the visitor (our
    server makes the request). Lists are kept for CACHE_TTL_S (1 day), so
    most analyses make no request at all.

WHAT THE ANSWER MEANS (shown on the website):
    It says whether this MODEL / VERSION gets updates TODAY. It does not say
    which updates that particular phone had installed. A phone that stopped
    getting security updates keeps all its known holes for ever.

UNTRUSTED ANSWER:
    The list comes from the internet, so dates must be real YYYY-MM-DD
    dates, names and versions are checked and cut short, and anything odd
    is skipped. Never raises: the analysis must never fail because of this.
"""

import datetime as dt
import re
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.device.software_version import OsVersion

# SETTINGS (core/config.py, .env): DEVICE_SUPPORT_ENABLED=false sends
# nothing at all ("disabled"); ENDOFLIFE_API_URL is where lists come from.
PAGE_URL = "https://endoflife.date/{product}"
TIMEOUT_S = 6.0              # runs inside the analysis: keep it short
CACHE_TTL_S = 24 * 3600.0    # endoflife.date changes a few times a day at most
MAX_TEXT = 80
MAX_RELEASES = 2000          # a list longer than this is not believed
NOTE = (
    "From endoflife.date. It says whether this model or version gets updates "
    "today, not which updates this particular phone had installed."
)

# Phone maker (EXIF Make, lower case) -> endoflife.date device list.
DEVICE_PRODUCTS: dict[str, str] = {
    "apple": "iphone",
    "google": "pixel",
    "samsung": "samsung-mobile",
    "oneplus": "oneplus",
    "hmd global": "nokia",
    "nokia": "nokia",
    "fairphone": "fairphone",
}
# The maker's name, added in front of list labels that leave it out
# ("15 Pro" in the iPhone list = "iPhone 15 Pro").
LABEL_PREFIX: dict[str, str] = {
    "iphone": "iPhone",
    "pixel": "",
    "samsung-mobile": "Samsung",
    "oneplus": "OnePlus",
    "nokia": "Nokia",
    "fairphone": "Fairphone",
}
OS_LABELS: dict[str, str] = {"ios": "iOS", "ipados": "iPadOS", "android": "Android"}

Status = Literal["found", "none", "unavailable", "skipped", "disabled"]
Updates = Literal["yes", "ended", "unknown"]

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VERSION = re.compile(r"^\d{1,3}(?:\.\d{1,4}){0,3}$")


class SupportEntry(BaseModel):
    """What endoflife.date says about one device model or one OS version."""

    product: str                         # "iphone", "ios" ...
    name: str                            # "iPhone XR", "iOS 17"
    release_date: str | None = None      # "2018-10-26"
    security_updates: Updates = "unknown"
    security_until: str | None = None    # last day of security updates (past or future)
    upgrades_ended: bool | None = None   # no more NEW versions (only fixes), if known
    upgrades_until: str | None = None
    latest_version: str | None = None    # newest version of this line: "17.7.7"
    latest_date: str | None = None
    photo_version: str | None = None     # what the photo says: "17.2.1"
    behind_latest: bool | None = None    # photo_version older than latest_version
    page_url: str                        # https://endoflife.date/iphone


class SupportInfo(BaseModel):
    """Support status of the phone and its software, or why there is none."""

    status: Status
    device: SupportEntry | None = None
    software: SupportEntry | None = None
    reason: str | None = None            # why a part is missing (ours, safe to show)
    note: str = NOTE
    source: str = "endoflife.date"


# ---------------------------------------------------------------------------
# Kept lists (shared by all uploads, in memory)
# ---------------------------------------------------------------------------
_cache: dict[str, tuple[float, list[dict]]] = {}
# How requests travel when no client is passed. None = the real internet.
# Tests put a fake server here (tests/conftest.py).
_transport: httpx.AsyncBaseTransport | None = None


def clear_cache() -> None:
    """Forget every kept list (used by tests)."""
    _cache.clear()


# ---------------------------------------------------------------------------
# Checking what endoflife.date sent
# ---------------------------------------------------------------------------
def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())[:MAX_TEXT]
    return value if value and value.isprintable() else None


def _date(value: Any) -> str | None:
    if not isinstance(value, str) or not _DATE.match(value):
        return None
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return None
    return value


def _version(value: Any) -> str | None:
    return value if isinstance(value, str) and _VERSION.match(value) else None


def _releases(answer: Any) -> list[dict] | None:
    """The list of releases from an API v1 answer, or None if it looks wrong."""
    if not isinstance(answer, dict):
        return None
    result = answer.get("result")
    releases = result.get("releases") if isinstance(result, dict) else None
    if not isinstance(releases, list) or len(releases) > MAX_RELEASES:
        return None
    return [r for r in releases if isinstance(r, dict)]


async def _get_list(product: str, client: httpx.AsyncClient | None) -> list[dict] | None:
    """A product's releases, from the cache or endoflife.date. None = failed."""
    kept = _cache.get(product)
    if kept and time.monotonic() - kept[0] < CACHE_TTL_S:
        return kept[1]
    url = get_settings().endoflife_api_url.replace("{product}", product)
    headers = {"Accept": "application/json", "User-Agent": f"NetraAI-DeviceSupport/0.1 httpx/{httpx.__version__}"}
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as own:
                response = await own.get(url, headers=headers)
        else:
            response = await client.get(url, headers=headers)
        if response.status_code != 200:
            return None
        releases = _releases(response.json())
    except (httpx.HTTPError, ValueError):
        return None                       # down, slow, or not JSON
    if releases is None:
        return None
    _cache[product] = (time.monotonic(), releases)
    return releases


# ---------------------------------------------------------------------------
# Turning one release into a SupportEntry
# ---------------------------------------------------------------------------
def _as_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _entry(product: str, name: str, release: dict, photo_version: str | None = None) -> SupportEntry:
    is_eol = release.get("isEol")
    updates: Updates = "ended" if is_eol is True else "yes" if is_eol is False else "unknown"
    eoas = release.get("isEoas")
    latest = release.get("latest") if isinstance(release.get("latest"), dict) else {}
    latest_version = _version(latest.get("name"))

    behind = None
    if photo_version and latest_version:
        behind = _as_numbers(photo_version) < _as_numbers(latest_version)

    return SupportEntry(
        product=product,
        name=name,
        release_date=_date(release.get("releaseDate")),
        security_updates=updates,
        security_until=_date(release.get("eolFrom")),
        upgrades_ended=eoas if isinstance(eoas, bool) else None,
        upgrades_until=_date(release.get("eoasFrom")),
        latest_version=latest_version,
        latest_date=_date(latest.get("date")),
        photo_version=photo_version,
        behind_latest=behind,
        page_url=PAGE_URL.format(product=product),
    )


# ---------------------------------------------------------------------------
# Finding the device and the OS version in the lists
# ---------------------------------------------------------------------------
def _same(a: str, b: str) -> bool:
    """Equal names, ignoring upper/lower case and extra spaces."""
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def _find_device(product: str, make: str, model: str, releases: list[dict]) -> tuple[str, dict] | None:
    """The release whose name is EXACTLY the photo's model (with or without
    the maker's name in front), else None. No fuzzy matching."""
    prefix = LABEL_PREFIX[product]
    asked = {model, f"{make} {model}"}
    for release in releases:
        label = _text(release.get("label"))
        if not label:
            continue
        full = label if not prefix or label.lower().startswith(prefix.lower()) else f"{prefix} {label}"
        if any(_same(full, a) or _same(label, a) for a in asked):
            return full, release
    return None


def _find_os(os_version: OsVersion, releases: list[dict]) -> dict | None:
    """The release line of this version: Android "12.1" first tries the
    "12.1" line, then "12"; iOS "17.2.1" uses "17"; Android "8" also "8.0"."""
    parts = os_version.version.split(".")
    wanted = []
    if len(parts) >= 2:
        wanted.append(f"{parts[0]}.{parts[1]}")
    wanted += [os_version.major, f"{os_version.major}.0"]
    by_name = {r.get("name"): r for r in releases if isinstance(r.get("name"), str)}
    for name in wanted:
        if name in by_name:
            return by_name[name]
    return None


# ---------------------------------------------------------------------------
# The public function
# ---------------------------------------------------------------------------
def _device_name(make: str, model: str) -> str:
    """ "OPPO" + "OPPO Reno10 5G" -> "OPPO Reno10 5G": the brand only once."""
    return model if model.lower().startswith(make.lower()) else f"{make} {model}"


async def check_support(
    make: str | None,
    model: str | None,
    os_version: OsVersion | None,
    client: httpx.AsyncClient | None = None,
) -> SupportInfo:
    """Support status of the photo's device and OS version. Never raises."""
    if not get_settings().device_support_enabled:
        return SupportInfo(status="disabled", reason="The support check is switched off on this server.")
    make_text = _text(make)
    model_text = _text(model)
    product = DEVICE_PRODUCTS.get(make_text.lower()) if make_text else None
    if product == "iphone" and not (model_text or "").lower().startswith("iphone"):
        product = None                    # an iPad or Mac: not in the iPhone list

    if not (make_text and model_text) and os_version is None:
        return SupportInfo(status="skipped", reason="The photo names no phone and no software version.")

    device = software = None
    reasons: list[str] = []
    failed = False

    if product and model_text:
        releases = await _get_list(product, client)
        if releases is None:
            failed = True
            reasons.append("endoflife.date did not answer for the phone.")
        else:
            match = _find_device(product, make_text, model_text, releases)
            if match:
                device = _entry(product, match[0], match[1])
            else:
                reasons.append(f'"{model_text}" is not a name endoflife.date lists (model codes are not translated).')
    elif make_text and model_text:
        # iPads and Macs have no device list (iPadOS itself is checked below).
        reasons.append(f"endoflife.date has no device list for the {_device_name(make_text, model_text)}.")

    if os_version is not None:
        releases = await _get_list(os_version.os, client)
        if releases is None:
            failed = True
            reasons.append("endoflife.date did not answer for the software.")
        else:
            line = _find_os(os_version, releases)
            label = OS_LABELS[os_version.os]
            if line:
                line_name = _text(line.get("name")) or os_version.major
                software = _entry(os_version.os, f"{label} {line_name}", line, photo_version=os_version.version)
            else:
                reasons.append(f"endoflife.date does not list {label} {os_version.major}.")
    else:
        reasons.append("The photo does not say which software version the phone ran.")

    if device or software:
        status: Status = "found"
    elif failed:
        status = "unavailable"
    else:
        status = "none"
    return SupportInfo(status=status, device=device, software=software, reason=" ".join(reasons) or None)
