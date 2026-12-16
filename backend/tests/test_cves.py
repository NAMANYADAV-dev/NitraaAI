"""
test_cves.py  -  "Which known security bugs affect the software version in
the photo?" (services/device/cves.py, facts from NVD + CISA's list).

No test touches the real NVD: a fake server (FakeNvd) answers with small
made-up bug entries shaped like NVD's API 2.0 (checked live, 2026-12-13).

WHAT IT CHECKS:
    1. The strict version check (`_affects`): ranges, exact versions, and
       the two real traps found while testing - an exploited bug only
       findable through its 17.0-17.3 range (like CVE-2024-23222), and
       old "iOS 1.0" / "every version" entries that must NOT count. Apps
       that merely run on iOS, and other products, do not count either.
    2. Severity (CVSS 4.0 > 3.1 > 3.0, never 2.0), counts, the exploited
       list (newest first) and the "most severe" list.
    3. Untrusted answers: bad IDs, dates and scores are dropped, texts cut.
    4. The request: the exact CPE name ("17.2.1", Android "13.0"), nothing
       about the photo, and the API key ONLY in NVD's header.
    5. NVD's limit (5 / 50 per 30 s) -> "busy"; 403/429 -> "busy";
       down or nonsense -> "unavailable"; several pages are joined.
    6. Kept answers (1 day), failures not kept; "skipped" and "disabled".
    Run with:   uv run pytest
"""

import asyncio
import json

import httpx
import pytest

from app.core.config import Settings
from app.services.device import cves
from app.services.device.cves import MAX_SUMMARY, MAX_TOP, find_cves
from app.services.device.software_version import OsVersion

IOS = "apple:iphone_os"


# ---------------------------------------------------------------------------
# Building fake NVD entries
# ---------------------------------------------------------------------------
def cpe(product=IOS, version="*", part="o") -> str:
    return f"cpe:2.3:{part}:{product}:{version}:*:*:*:*:*:*:*"


def match(product=IOS, version="*", vulnerable=True, **ranges) -> dict:
    """One cpeMatch entry; ranges like versionEndExcluding="17.3"."""
    return {"vulnerable": vulnerable, "criteria": cpe(product, version), **ranges}


def bug(cve_id, *matches, severity="HIGH", score=7.5, metric="cvssMetricV31", kev=None,
        published="2024-01-23T00:15:00.000", text="A bug.", lang="en") -> dict:
    entry = {
        "id": cve_id,
        "published": published,
        "descriptions": [{"lang": lang, "value": text}],
        "metrics": {metric: [{"cvssData": {"baseSeverity": severity, "baseScore": score}}]} if metric else {},
        "configurations": [{"nodes": [{"cpeMatch": list(matches)}]}],
    }
    if kev:
        entry["cisaExploitAdd"] = kev
    return entry


class FakeNvd:
    """A fake NVD: serves `bugs` in pages, remembers every request."""

    def __init__(self, bugs=(), status=200, body=None):
        self.bugs = list(bugs)
        self.status = status
        self.body = body
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status)
        if self.body is not None:
            return httpx.Response(200, text=self.body)
        start = int(request.url.params["startIndex"])
        size = int(request.url.params["resultsPerPage"])
        page = self.bugs[start:start + size]
        return httpx.Response(200, json={
            "resultsPerPage": len(page), "startIndex": start, "totalResults": len(self.bugs),
            "vulnerabilities": [{"cve": b} for b in page],
        })


def use(monkeypatch, server: FakeNvd) -> FakeNvd:
    monkeypatch.setattr(cves, "_transport", httpx.MockTransport(server))
    return server


def os(name="ios", version="17.2.1") -> OsVersion:
    return OsVersion(os=name, version=version, major=version.split(".")[0], raw=version)


def run(os_version, **kwargs):
    return asyncio.run(find_cves(os_version, **kwargs))


# ---------------------------------------------------------------------------
# 1. Does the bug really affect our version?
# ---------------------------------------------------------------------------
REAL_TRAPS = [
    # Like CVE-2024-23222: exploited, fixed in 17.3, listed with ranges
    # for several lines. Only the 17.0-17.3 range contains 17.2.1.
    bug("CVE-2024-23222",
        match(product="apple:safari", versionEndExcluding="17.3"),
        match(versionEndExcluding="15.8.7"),
        match(versionStartIncluding="16.0", versionEndExcluding="16.7.5"),
        match(versionStartIncluding="17.0", versionEndExcluding="17.3"),
        kev="2024-01-23"),
    # Like CVE-2008-1586: "every version" marked NOT vulnerable, and exact
    # old versions marked vulnerable. Must not count for 17.2.1.
    bug("CVE-2008-1586",
        match(vulnerable=False),
        match(version="1.0"), match(version="1.0.1"),
        published="2008-07-01T00:00:00.000"),
    # "Every version" with no range at all: not trusted.
    bug("CVE-2009-0001", match()),
    # An app that runs ON iOS (iOS is only its platform): not an iOS bug.
    bug("CVE-2024-3661", {"vulnerable": True,
                          "criteria": "cpe:2.3:a:paloaltonetworks:globalprotect:*:*:*:*:*:iphone_os:*:*"}),
    # Already fixed before our version.
    bug("CVE-2023-41991", match(versionEndExcluding="16.7")),
    bug("CVE-2023-5217", match(versionStartIncluding="17.0", versionEndExcluding="17.0.3")),
]


def test_real_traps(monkeypatch):
    use(monkeypatch, FakeNvd(REAL_TRAPS))
    report = run(os("ios", "17.2.1"))
    assert report.status == "found"
    assert report.total == 1
    item = report.exploited[0]
    assert item.id == "CVE-2024-23222"
    assert item.fixed_in == "17.3"
    assert item.exploited is True
    assert item.exploited_since == "2024-01-23"
    assert item.url == "https://nvd.nist.gov/vuln/detail/CVE-2024-23222"


@pytest.mark.parametrize("ranges, affected", [
    ({"versionEndExcluding": "17.3"}, True),
    ({"versionEndExcluding": "17.2.1"}, False),          # fixed IN our version
    ({"versionEndIncluding": "17.2.1"}, True),
    ({"versionEndIncluding": "17.2"}, False),
    ({"versionStartIncluding": "17.2.1", "versionEndExcluding": "18.0"}, True),
    ({"versionStartExcluding": "17.2.1", "versionEndExcluding": "18.0"}, False),
    ({"versionStartIncluding": "18.0"}, False),
    ({"versionStartIncluding": "17.0"}, True),           # open end: still affected
    ({"versionEndExcluding": "17.10"}, True),            # numbers, not text: 10 > 2
    ({"versionEndExcluding": "not-a-version"}, False),   # unreadable = no range
])
def test_version_ranges(monkeypatch, ranges, affected):
    use(monkeypatch, FakeNvd([bug("CVE-2025-0001", match(**ranges))]))
    report = run(os("ios", "17.2.1"))
    assert report.total == (1 if affected else 0)


def test_exact_version_counts_without_fix_version(monkeypatch):
    use(monkeypatch, FakeNvd([bug("CVE-2025-0002", match(version="17.2.1")),
                              bug("CVE-2025-0003", match(version="17.2"))]))
    report = run(os("ios", "17.2.1"))
    assert [i.id for i in report.top] == ["CVE-2025-0002"]
    assert report.top[0].fixed_in is None


def test_other_os_does_not_count(monkeypatch):
    use(monkeypatch, FakeNvd([bug("CVE-2025-0004", match(product="apple:ipados", versionEndExcluding="18.0"))]))
    assert run(os("ios", "17.2.1")).total == 0
    assert run(os("ipados", "17.2.1")).total == 1


def test_nothing_affected_is_none(monkeypatch):
    use(monkeypatch, FakeNvd(REAL_TRAPS[1:]))
    report = run(os("ios", "17.2.1"))
    assert report.status == "none"
    assert report.total == 0
    assert "no bugs with version data" in report.reason


# ---------------------------------------------------------------------------
# 2. Severity, counts, the two lists
# ---------------------------------------------------------------------------
def in_range(cve_id, **kw):
    return bug(cve_id, match(versionEndExcluding="18.0"), **kw)


def test_severity_counts_and_lists(monkeypatch):
    bugs = [
        in_range("CVE-2024-0001", severity="CRITICAL", score=9.8),
        in_range("CVE-2024-0002", severity="CRITICAL", score=10.0),
        in_range("CVE-2024-0003", severity="LOW", score=2.0),
        in_range("CVE-2024-0004", severity="MEDIUM", score=5.5, kev="2024-03-01"),
        in_range("CVE-2024-0005", severity="HIGH", score=8.8, kev="2025-06-01"),
        in_range("CVE-2024-0006", metric="cvssMetricV2", severity="HIGH"),     # old 2.0 score only
    ]
    use(monkeypatch, FakeNvd(bugs))
    report = run(os("ios", "17.2.1"))

    assert report.total == 6
    assert report.by_severity == {"critical": 2, "high": 1, "medium": 1, "low": 1, "unknown": 1}
    assert report.exploited_count == 2
    assert [i.id for i in report.exploited] == ["CVE-2024-0005", "CVE-2024-0004"]   # newest first
    # Most severe first, higher score first; exploited ones are not repeated.
    assert [i.id for i in report.top] == ["CVE-2024-0002", "CVE-2024-0001", "CVE-2024-0003", "CVE-2024-0006"]
    assert report.top[-1].severity == "unknown" and report.top[-1].score is None


def test_cvss4_is_preferred(monkeypatch):
    entry = in_range("CVE-2025-0010", severity="MEDIUM", score=5.0)
    entry["metrics"]["cvssMetricV40"] = [{"cvssData": {"baseSeverity": "CRITICAL", "baseScore": 9.3}}]
    use(monkeypatch, FakeNvd([entry]))
    item = run(os()).top[0]
    assert (item.severity, item.score) == ("critical", 9.3)


def test_top_list_is_short(monkeypatch):
    use(monkeypatch, FakeNvd([in_range(f"CVE-2024-{1000 + i}") for i in range(MAX_TOP + 5)]))
    report = run(os())
    assert report.total == MAX_TOP + 5
    assert len(report.top) == MAX_TOP


# ---------------------------------------------------------------------------
# 3. Untrusted answers
# ---------------------------------------------------------------------------
def test_odd_values_are_dropped(monkeypatch):
    bugs = [
        in_range("not-a-cve"),                                         # skipped
        in_range("CVE-2024-0020", score=99, published="yesterday", kev="soon"),
        in_range("CVE-2024-0021", text="x" * 1000),
        in_range("CVE-2024-0022", text="Ein Fehler.", lang="de"),
        in_range("CVE-2024-0023", severity="EXTREME"),
    ]
    use(monkeypatch, FakeNvd(bugs))
    report = run(os())
    items = {i.id: i for i in report.top}

    assert report.total == 4
    assert "not-a-cve" not in items
    odd = items["CVE-2024-0020"]
    assert odd.score is None                       # 99 is not a CVSS score
    assert odd.published is None
    assert odd.exploited is False and odd.exploited_since is None
    assert len(items["CVE-2024-0021"].summary) == MAX_SUMMARY
    assert items["CVE-2024-0021"].summary.endswith("…")
    assert items["CVE-2024-0022"].summary is None  # English only
    assert items["CVE-2024-0023"].severity == "unknown"


# ---------------------------------------------------------------------------
# 4. What is sent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("os_name, version, cpe_name", [
    ("ios", "17.2.1", "cpe:2.3:o:apple:iphone_os:17.2.1:*:*:*:*:*:*:*"),
    ("ios", "18", "cpe:2.3:o:apple:iphone_os:18.0:*:*:*:*:*:*:*"),
    ("ipados", "18.1", "cpe:2.3:o:apple:ipados:18.1:*:*:*:*:*:*:*"),
    ("android", "13", "cpe:2.3:o:google:android:13.0:*:*:*:*:*:*:*"),
    ("android", "12.1.0", "cpe:2.3:o:google:android:12.1:*:*:*:*:*:*:*"),
])
def test_exact_cpe_name_is_asked(monkeypatch, os_name, version, cpe_name):
    server = use(monkeypatch, FakeNvd())
    report = run(os(os_name, version))
    request = server.requests[0]
    assert request.url.host == "services.nvd.nist.gov"
    assert dict(request.url.params) == {"cpeName": cpe_name, "resultsPerPage": "2000", "startIndex": "0"}
    assert report.version == cpe_name.split(":")[5]


def test_android_note_explains_patches(monkeypatch):
    use(monkeypatch, FakeNvd())
    assert "monthly patches" in run(os("android", "13")).note
    assert "monthly patches" not in run(os("ios", "17.2.1")).note


def test_no_key_means_no_key_header(monkeypatch):
    server = use(monkeypatch, FakeNvd())
    run(os())
    assert "apikey" not in server.requests[0].headers


def test_key_from_settings_goes_only_in_the_header(monkeypatch):
    key = "test-nvd-key-0000"
    monkeypatch.setattr(cves, "get_settings", lambda: Settings(_env_file=None, nvd_api_key=key))
    server = use(monkeypatch, FakeNvd([in_range("CVE-2024-0030")]))
    report = run(os())
    request = server.requests[0]
    assert request.headers["apiKey"] == key
    assert key not in str(request.url)
    assert key not in report.model_dump_json()


def test_address_comes_from_the_settings(monkeypatch):
    monkeypatch.setattr(cves, "get_settings",
                        lambda: Settings(_env_file=None, nvd_api_url="https://nvd-mirror.example/cves"))
    server = use(monkeypatch, FakeNvd())
    run(os())
    assert str(server.requests[0].url).startswith("https://nvd-mirror.example/cves?")


# ---------------------------------------------------------------------------
# 5. NVD's limit, errors, pages
# ---------------------------------------------------------------------------
def test_five_requests_per_30_seconds_without_key(monkeypatch):
    server = use(monkeypatch, FakeNvd())
    for minor in range(5):
        assert run(os("ios", f"17.{minor}")).status == "none"
    busy = run(os("ios", "17.9"))
    assert busy.status == "busy"
    assert "Try again" in busy.reason
    assert len(server.requests) == 5                # the 6th was never sent


def test_a_key_allows_more(monkeypatch):
    server = use(monkeypatch, FakeNvd())
    for minor in range(8):
        assert run(os("ios", f"17.{minor}"), api_key="k").status == "none"
    assert len(server.requests) == 8


def test_requests_count_again_after_30_seconds(monkeypatch):
    use(monkeypatch, FakeNvd())
    for minor in range(5):
        run(os("ios", f"17.{minor}"))
    monkeypatch.setattr(cves, "WINDOW_S", 0.0)       # the window has passed
    assert run(os("ios", "17.9")).status == "none"


@pytest.mark.parametrize("status, expected", [(403, "busy"), (429, "busy"), (503, "unavailable"), (500, "unavailable")])
def test_nvd_errors(monkeypatch, status, expected):
    use(monkeypatch, FakeNvd(status=status))
    assert run(os()).status == expected


@pytest.mark.parametrize("body", ["<html>down</html>", json.dumps({"vulnerabilities": []}), json.dumps([1])])
def test_nonsense_is_unavailable(monkeypatch, body):
    use(monkeypatch, FakeNvd(body=body))
    report = run(os())
    assert report.status == "unavailable"
    assert report.reason == "NVD did not answer."


def test_default_fake_internet_is_down():
    """conftest.py's fake answers 503: no test reaches the real NVD."""
    assert run(os()).status == "unavailable"


def test_pages_are_joined(monkeypatch):
    monkeypatch.setattr(cves, "PAGE_SIZE", 2)
    server = use(monkeypatch, FakeNvd([in_range(f"CVE-2024-{2000 + i}") for i in range(5)]))
    report = run(os(), api_key="k")
    assert report.total == 5
    assert [r.url.params["startIndex"] for r in server.requests] == ["0", "2", "4"]


def test_page_count_is_capped(monkeypatch):
    monkeypatch.setattr(cves, "PAGE_SIZE", 1)
    server = use(monkeypatch, FakeNvd([in_range(f"CVE-2024-{3000 + i}") for i in range(10)]))
    run(os(), api_key="k")
    assert len(server.requests) == cves.MAX_PAGES


# ---------------------------------------------------------------------------
# 6. Kept answers, skipped, disabled
# ---------------------------------------------------------------------------
def test_answers_are_kept(monkeypatch):
    server = use(monkeypatch, FakeNvd([in_range("CVE-2024-0040")]))
    first = run(os("ios", "17.2.1"))
    second = run(os("ios", "17.2.1"))
    assert len(server.requests) == 1
    assert first == second
    second.top.clear()                               # a kept answer cannot be changed from outside
    assert run(os("ios", "17.2.1")).total == 1


def test_old_answers_are_asked_again(monkeypatch):
    monkeypatch.setattr(cves, "CACHE_TTL_S", 0.0)
    server = use(monkeypatch, FakeNvd())
    run(os())
    run(os())
    assert len(server.requests) == 2


def test_failures_are_not_kept(monkeypatch):
    use(monkeypatch, FakeNvd(status=503))
    assert run(os()).status == "unavailable"
    use(monkeypatch, FakeNvd([in_range("CVE-2024-0041")]))
    assert run(os()).status == "found"


def test_no_version_is_skipped(monkeypatch):
    server = use(monkeypatch, FakeNvd())
    report = run(None)
    assert report.status == "skipped"
    assert "does not say which software version" in report.reason
    assert server.requests == []


def test_switched_off_sends_nothing(monkeypatch):
    monkeypatch.setattr(cves, "get_settings", lambda: Settings(_env_file=None, device_cves_enabled=False))
    server = use(monkeypatch, FakeNvd())
    assert run(os()).status == "disabled"
    assert server.requests == []


def test_apple_boilerplate_is_dropped_so_the_impact_stays():
    from app.services.device.cves import _drop_boilerplate

    text = ("The issue was addressed with improved checks. This issue is fixed in Safari 17.5, iOS 16.7.8 and "
            "iPadOS 16.7.8, iOS 17.5 and iPadOS 17.5, macOS Sonoma 14.5. An attacker with arbitrary read and "
            "write capability may be able to bypass Pointer Authentication.")
    assert _drop_boilerplate(text) == ("An attacker with arbitrary read and write capability may be able to "
                                       "bypass Pointer Authentication.")
    plain = "A use-after-free in the kernel allows a local attacker to gain root."
    assert _drop_boilerplate(plain) == plain
    only = "This issue is fixed in iOS 17.5."
    assert _drop_boilerplate(only) == only          # nothing else left: kept as it is
