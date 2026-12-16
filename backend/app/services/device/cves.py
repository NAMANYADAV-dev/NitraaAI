"""
cves.py  -  Phase 5c: which KNOWN security bugs (CVEs) affect the iOS /
iPadOS / Android version written in the photo, and which of them are
being used in real attacks. Facts from NVD (the US government's National
Vulnerability Database, run by NIST).

WHAT IT DOES:
    `await find_cves(OsVersion(os="ios", version="17.2.1", ...))` returns a
    CveReport like
        total 1247   by severity: critical 83, high 368, medium 714, low 82
        exploited 21 (on CISA's "Known Exploited Vulnerabilities" list)
        each with its CVE id, severity, the version that fixed it
        ("fixed in 17.3") and a link to the NVD page.

FACTS ONLY, NO GUESSING (the user's rule, 2026-12-13):
    Needs the version the photo ITSELF states (software_version.py). No
    version -> "skipped". We never guess a version from the phone model.

HOW WE ASK NVD (learned by testing on 2026-12-13):
    - `cpeName=cpe:2.3:o:apple:iphone_os:17.2.1:*:*:...` is the search that
      works. (`virtualMatchString` MISSED real bugs, e.g. CVE-2024-23222,
      an exploited iOS bug fixed in 17.3.)
    - NVD also returns very old entries that list "every version" or only
      exact old versions (CVE-2008-1586 lists iOS 1.0 ... ). So we check
      every answer ourselves (`_affects`): a bug counts ONLY if one of its
      "vulnerable" entries for this exact OS names our version, or a
      version RANGE that contains it. "All versions" with no range is not
      counted, and neither are apps that merely run on the OS.
    - CISA's exploited list comes inside the same answer (`cisaExploitAdd`),
      so no second source is needed.

WHAT THE NUMBERS MEAN (shown on the website):
    "Known bugs in this software version, fixed in later versions." They
    do NOT mean this phone was hacked. Android numbers are for the Android
    version as Google released it: the phone maker's monthly patches may
    have fixed some (the photo does not say the patch level). NVD is slow
    to add version data to new bugs, so the count is a MINIMUM.

PRIVACY:
    Only the OS name and version text go to NVD ("iphone_os 17.2.1") -
    never the photo, the phone model or anything about the visitor (our
    server makes the request). Answers are kept for CACHE_TTL_S (1 day)
    per version, so photos from the same version cost nothing.

NVD'S LIMITS:
    Without an API key NVD allows 5 requests in any 30 seconds; with a free
    key, 50. We keep count ourselves and answer "busy" instead of breaking
    the rule. One version = 1 request (2 for Android versions with over
    2000 bugs). Answers are big (~7-10 MB), so the time limit is generous.

UNTRUSTED ANSWER:
    IDs must look like CVE-YYYY-NNNN, dates and scores are checked, texts
    are cut. Never raises: the analysis must never fail because of this.
"""

import re
import time
from collections import deque
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.device.software_version import OsVersion

# SETTINGS (core/config.py, .env): DEVICE_CVES_ENABLED=false sends nothing
# ("disabled"); NVD_API_URL is NVD's address; NVD_API_KEY (optional) raises
# NVD's limit from 5 to 50 requests per 30 s. The key goes ONLY in the
# "apiKey" header to NVD and is never logged or put in an answer.
DETAIL_URL = "https://nvd.nist.gov/vuln/detail/{cve_id}"
TIMEOUT_S = 20.0
PAGE_SIZE = 2000              # NVD's biggest page
MAX_PAGES = 3                 # 6000 bugs is more than any version has had
WINDOW_S = 30.0               # NVD counts requests in any 30 seconds ...
LIMIT_NO_KEY = 5              # ... 5 without a key
LIMIT_WITH_KEY = 50           # ... 50 with one
CACHE_SIZE = 200
CACHE_TTL_S = 24 * 3600.0
MAX_EXPLOITED = 50            # exploited bugs listed one by one
MAX_TOP = 10                  # most severe other bugs listed one by one
MAX_SUMMARY = 240

NOTE = (
    "Known security bugs in this software version, from NVD. They were fixed in "
    "later versions. This does not mean the phone was hacked. The count is a "
    "minimum: NVD adds version data to new bugs slowly."
)
ANDROID_NOTE = (
    " For Android it is the version as Google released it: the phone maker's "
    "monthly patches may have fixed some, and the photo does not say which."
)

# Our OS name -> "vendor:product" in NVD's CPE names.
CPE_PRODUCTS: dict[str, str] = {
    "ios": "apple:iphone_os",
    "ipados": "apple:ipados",
    "android": "google:android",
}

Status = Literal["found", "none", "busy", "unavailable", "skipped", "disabled"]
Severity = Literal["critical", "high", "medium", "low", "unknown"]

_CVE_ID = re.compile(r"^CVE-\d{4}-\d{4,7}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_VERSION = re.compile(r"^\d{1,4}(?:\.\d{1,5}){0,4}$")
_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "unknown": 4}


class CveItem(BaseModel):
    """One known security bug."""

    id: str                          # "CVE-2024-23222"
    severity: Severity
    score: float | None = None       # CVSS base score, 0-10
    published: str | None = None     # "2024-01-23"
    fixed_in: str | None = None      # "17.3": the first version without it, if NVD says
    exploited: bool = False          # on CISA's Known Exploited list
    exploited_since: str | None = None   # when CISA added it
    summary: str | None = None       # NVD's description, cut short
    url: str                         # https://nvd.nist.gov/vuln/detail/CVE-...


class CveReport(BaseModel):
    """Known bugs in the photo's software version, or why there is none."""

    status: Status
    os: str | None = None            # "ios"
    version: str | None = None       # "17.2.1" (as asked from NVD)
    total: int = 0
    by_severity: dict[str, int] = {}
    exploited_count: int = 0
    exploited: list[CveItem] = []    # every exploited bug (up to MAX_EXPLOITED), newest first
    top: list[CveItem] = []          # the most severe of the rest
    reason: str | None = None
    note: str = NOTE
    source: str = "NVD (NIST) and the CISA Known Exploited Vulnerabilities list"


# ---------------------------------------------------------------------------
# Kept answers and NVD's request limit (shared by all uploads, in memory)
# ---------------------------------------------------------------------------
_cache: dict[tuple[str, str], tuple[float, CveReport]] = {}
_sent: deque[float] = deque()        # when our recent requests went out
# How requests travel when no client is passed. None = the real internet.
# Tests put a fake server here (tests/conftest.py).
_transport: httpx.AsyncBaseTransport | None = None


def clear_cache() -> None:
    """Forget kept answers and the request count (used by tests)."""
    _cache.clear()
    _sent.clear()


def _may_send(limit: int) -> bool:
    """True (and counted) if one more request stays within NVD's limit."""
    now = time.monotonic()
    while _sent and now - _sent[0] > WINDOW_S:
        _sent.popleft()
    if len(_sent) >= limit:
        return False
    _sent.append(now)
    return True


# ---------------------------------------------------------------------------
# Does this bug really affect our version?
# ---------------------------------------------------------------------------
def _numbers(version: Any) -> tuple[int, ...] | None:
    if not isinstance(version, str) or not _VERSION.match(version):
        return None
    return tuple(int(part) for part in version.split("."))


def _affects(cve: dict, product: str, version: tuple[int, ...]) -> tuple[bool, str | None]:
    """(affected?, fixed-in version). Only "vulnerable" entries for this
    exact OS count, with our exact version or a range that contains it."""
    for config in cve.get("configurations") or []:
        if not isinstance(config, dict):
            continue
        for node in config.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            for match in node.get("cpeMatch") or []:
                if not isinstance(match, dict) or match.get("vulnerable") is not True:
                    continue
                parts = str(match.get("criteria", "")).split(":")
                if len(parts) < 6 or f"{parts[3]}:{parts[4]}" != product:
                    continue
                exact = parts[5]
                if exact not in ("*", "-"):
                    if _numbers(exact) == version:
                        return True, None
                    continue
                start_in = _numbers(match.get("versionStartIncluding"))
                start_ex = _numbers(match.get("versionStartExcluding"))
                end_in = _numbers(match.get("versionEndIncluding"))
                end_ex = _numbers(match.get("versionEndExcluding"))
                if not (start_in or start_ex or end_in or end_ex):
                    continue                  # "every version": not trusted
                if start_in and version < start_in:
                    continue
                if start_ex and version <= start_ex:
                    continue
                if end_in and version > end_in:
                    continue
                if end_ex and version >= end_ex:
                    continue
                return True, match.get("versionEndExcluding")
    return False, None


def _severity(cve: dict) -> tuple[Severity, float | None]:
    """CVSS 4.0, else 3.1, else 3.0 (the old 2.0 scores are not used)."""
    metrics = cve.get("metrics")
    if not isinstance(metrics, dict):
        return "unknown", None
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30"):
        entries = metrics.get(key)
        if isinstance(entries, list) and entries and isinstance(entries[0], dict):
            data = entries[0].get("cvssData") or {}
            level = str(data.get("baseSeverity", "")).lower()
            score = data.get("baseScore")
            if level in _SEVERITY_ORDER:
                ok = isinstance(score, (int, float)) and not isinstance(score, bool) and 0 <= score <= 10
                return level, float(score) if ok else None  # type: ignore[return-value]
    return "unknown", None


# Apple's NVD texts start with two fixed sentences ("The issue was addressed
# with improved checks. This issue is fixed in iOS 17.5 and ...") and put
# the part that matters, what an attacker can do, LAST, where the 240-char
# cut removed it. Those two sentences add nothing here ("fixed in" is its
# own field), so they are dropped before the cut.
_SENTENCE_END = re.compile(r"(?<=\.)\s+(?=[A-Z])")
_BOILERPLATE = re.compile(r"^(?:(?:This|The|An?) .{0,120}? (?:was|were|has been) addressed\b|This issue is fixed in\b)")


def _drop_boilerplate(value: str) -> str:
    kept = [part for part in _SENTENCE_END.split(value) if not _BOILERPLATE.match(part)]
    return " ".join(kept) if kept else value


def _summary(cve: dict) -> str | None:
    for text in cve.get("descriptions") or []:
        if isinstance(text, dict) and text.get("lang") == "en" and isinstance(text.get("value"), str):
            value = _drop_boilerplate(" ".join(text["value"].split()))
            return value if len(value) <= MAX_SUMMARY else value[: MAX_SUMMARY - 1].rstrip() + "…"
    return None


def _item(cve: dict, fixed_in: str | None) -> CveItem | None:
    cve_id = cve.get("id")
    if not isinstance(cve_id, str) or not _CVE_ID.match(cve_id):
        return None
    severity, score = _severity(cve)
    published = cve.get("published")
    added = cve.get("cisaExploitAdd")
    return CveItem(
        id=cve_id,
        severity=severity,
        score=score,
        published=published[:10] if isinstance(published, str) and _DATE.match(published) else None,
        fixed_in=fixed_in if _numbers(fixed_in) else None,
        exploited=isinstance(added, str) and bool(_DATE.match(added)),
        exploited_since=added[:10] if isinstance(added, str) and _DATE.match(added) else None,
        summary=_summary(cve),
        url=DETAIL_URL.format(cve_id=cve_id),
    )


# ---------------------------------------------------------------------------
# Asking NVD
# ---------------------------------------------------------------------------
def _nvd_version(os_version: OsVersion) -> str:
    """The version as NVD writes it: Android "13" -> "13.0" (NVD uses
    major.minor), iOS "18" -> "18.0", iOS "17.2.1" stays."""
    parts = os_version.version.split(".")
    if os_version.os == "android":
        parts = parts[:2]
    if len(parts) == 1:
        parts.append("0")
    return ".".join(parts)


async def _fetch(cpe_name: str, api_key: str | None, client: httpx.AsyncClient) -> list[dict] | Literal["busy"] | None:
    """Every bug NVD lists for this CPE name (all pages). None = failed."""
    headers = {"Accept": "application/json", "User-Agent": f"NetraAI-DeviceCves/0.1 httpx/{httpx.__version__}"}
    if api_key:
        headers["apiKey"] = api_key
    limit = LIMIT_WITH_KEY if api_key else LIMIT_NO_KEY
    found: list[dict] = []
    for page in range(MAX_PAGES):
        if not _may_send(limit):
            return "busy"
        params = {"cpeName": cpe_name, "resultsPerPage": str(PAGE_SIZE), "startIndex": str(page * PAGE_SIZE)}
        response = await client.get(get_settings().nvd_api_url, params=params, headers=headers)
        if response.status_code in (403, 429, 503):
            return "busy" if response.status_code != 503 else None
        if response.status_code != 200:
            return None
        answer = response.json()
        items = answer.get("vulnerabilities") if isinstance(answer, dict) else None
        total = answer.get("totalResults") if isinstance(answer, dict) else None
        if not isinstance(items, list) or not isinstance(total, int):
            return None
        found += [i["cve"] for i in items if isinstance(i, dict) and isinstance(i.get("cve"), dict)]
        if (page + 1) * PAGE_SIZE >= total or not items:
            break
    return found


async def find_cves(
    os_version: OsVersion | None,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> CveReport:
    """Known bugs in the photo's OS version. Never raises.
    `api_key` None = use NVD_API_KEY from the settings (empty = no key)."""
    settings = get_settings()
    if not settings.device_cves_enabled:
        return CveReport(status="disabled", reason="The security-bug lookup is switched off on this server.")
    if api_key is None:
        api_key = settings.nvd_api_key.get_secret_value().strip() or None
    if os_version is None:
        return CveReport(status="skipped", reason="The photo does not say which software version the phone ran.")

    version = _nvd_version(os_version)
    wanted = _numbers(version)
    product = CPE_PRODUCTS[os_version.os]
    note = NOTE + (ANDROID_NOTE if os_version.os == "android" else "")
    key = (os_version.os, version)

    kept = _cache.get(key)
    if kept and time.monotonic() - kept[0] < CACHE_TTL_S:
        return kept[1].model_copy(deep=True)
    if wanted is None:
        return CveReport(status="skipped", os=os_version.os, version=version, note=note,
                         reason="The version number is not one NVD can look up.")

    cpe_name = f"cpe:2.3:o:{product}:{version}:*:*:*:*:*:*:*"
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=_transport) as own:
                cves = await _fetch(cpe_name, api_key, own)
        else:
            cves = await _fetch(cpe_name, api_key, client)
    except (httpx.HTTPError, ValueError):
        cves = None                            # down, slow, or not JSON

    if cves == "busy":
        return CveReport(status="busy", os=os_version.os, version=version, note=note,
                         reason="NVD's request limit is used up for now. Try again in a minute.")
    if cves is None:
        return CveReport(status="unavailable", os=os_version.os, version=version, note=note,
                         reason="NVD did not answer.")

    items: list[CveItem] = []
    for cve in cves:
        affected, fixed_in = _affects(cve, product, wanted)
        if affected and (item := _item(cve, fixed_in)):
            items.append(item)

    by_severity = {level: 0 for level in _SEVERITY_ORDER}
    for item in items:
        by_severity[item.severity] += 1
    exploited = sorted((i for i in items if i.exploited), key=lambda i: i.exploited_since or "", reverse=True)
    rest = sorted(
        (i for i in items if not i.exploited),
        key=lambda i: (_SEVERITY_ORDER[i.severity], -(i.score or 0), i.published or ""),
    )

    report = CveReport(
        status="found" if items else "none",
        os=os_version.os,
        version=version,
        total=len(items),
        by_severity=by_severity,
        exploited_count=len(exploited),
        exploited=exploited[:MAX_EXPLOITED],
        top=rest[:MAX_TOP],
        reason=None if items else "NVD lists no bugs with version data for this exact version.",
        note=note,
    )
    _cache[key] = (time.monotonic(), report)
    while len(_cache) > CACHE_SIZE:
        _cache.pop(next(iter(_cache)))
    return report.model_copy(deep=True)
