"""
test_eol.py  -  "Does this phone / software version still get security
updates?" (services/device/eol.py, facts from endoflife.date).

No test touches the real endoflife.date: a fake server (FakeEol) answers
with small made-up lists shaped like the real API v1 answers (checked
against the live site on 2026-12-13).

WHAT IT CHECKS:
    1. iPhone + iOS: support status, "security updates ended", "behind the
       newest version", link to the list.
    2. Names match EXACTLY (case and spaces ignored), never "close enough";
       model codes like Samsung's "SM-G991B" give "none".
    3. OS lines: Android "12.1" -> 12.1, "12" -> 12, "8" -> 8.0; unknown
       versions are reported, not guessed.
    4. Missing parts: iPad (no device list), OPPO (no list), no version,
       nothing at all ("skipped").
    5. Privacy: only the product name is requested, nothing from the photo.
    6. Kept lists: one request per product a day; failures are not kept.
    7. Down / nonsense answers -> "unavailable"; odd values are dropped.
    8. DEVICE_SUPPORT_ENABLED=false -> "disabled", nothing sent.
    Run with:   uv run pytest
"""

import asyncio
import json

import httpx
import pytest

from app.core.config import Settings
from app.services.device import eol
from app.services.device.eol import check_support
from app.services.device.software_version import OsVersion


def release(name, label=None, *, eol_flag=None, eol_from=None, eoas=None, eoas_from=None,
            latest=None, latest_date=None, released="2020-01-01") -> dict:
    """One release, shaped like endoflife.date's API v1."""
    return {
        "name": name, "label": label or name, "releaseDate": released,
        "isEol": eol_flag, "eolFrom": eol_from, "isEoas": eoas, "eoasFrom": eoas_from,
        "latest": {"name": latest, "date": latest_date} if latest else None,
    }


LISTS = {
    "iphone": [
        release("xr", "XR", eol_flag=True, eol_from="2026-04-22", released="2018-10-26"),
        release("15-pro", "15 Pro", eol_flag=False),
        release("15-pro-max", "15 Pro Max", eol_flag=False),
        release("se-3", "SE (3rd generation)", eol_flag=False),
    ],
    "pixel": [release("8", "Pixel 8", eol_flag=False, eol_from="2030-10-01", eoas=False, eoas_from="2030-10-01")],
    "samsung-mobile": [release("galaxy-s21-5g", "Galaxy S21 5G", eol_flag=True, eol_from="2026-01-01")],
    "oneplus": [release("12", "OnePlus 12", eol_flag=False), release("12r", "12R", eol_flag=False)],
    "ios": [
        release("27", eol_flag=False, latest="27.2.1", latest_date="2026-11-09"),
        release("17", eol_flag=True, eol_from="2025-05-13", eoas=True, latest="17.7.7"),
    ],
    "ipados": [release("18", eol_flag=False, latest="18.7.12")],
    "android": [
        release("13", eol_flag=True, eol_from="2026-02-02"),
        release("12.1", eol_flag=True, eol_from="2025-03-03"),
        release("12", eol_flag=True, eol_from="2025-03-03"),
        release("8.0", eol_flag=True, eol_from="2021-01-01"),
    ],
}


class FakeEol:
    """A fake endoflife.date: serves LISTS, remembers every request."""

    def __init__(self, lists=None, status=200, body=None):
        self.lists = LISTS if lists is None else lists
        self.status = status
        self.body = body                    # raw text instead of JSON, if set
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status)
        if self.body is not None:
            return httpx.Response(200, text=self.body)
        product = request.url.path.rsplit("/", 1)[-1]
        if product not in self.lists:
            return httpx.Response(404)
        return httpx.Response(200, json={"schema_version": "1.2.1", "result": {"name": product, "releases": self.lists[product]}})

    def products(self) -> list[str]:
        return [r.url.path.rsplit("/", 1)[-1] for r in self.requests]


@pytest.fixture
def fake(monkeypatch) -> FakeEol:
    server = FakeEol()
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(server))
    return server


def os(name: str, version: str) -> OsVersion:
    return OsVersion(os=name, version=version, major=version.split(".")[0], raw=version)


def check(make, model, os_version=None):
    return asyncio.run(check_support(make, model, os_version))


# --- 1. iPhone + iOS -------------------------------------------------------
def test_old_iphone_and_old_ios(fake):
    info = check("Apple", "iPhone XR", os("ios", "17.2.1"))
    assert info.status == "found"
    assert info.source == "endoflife.date"

    device = info.device
    assert device.name == "iPhone XR"
    assert device.product == "iphone"
    assert device.security_updates == "ended"
    assert device.security_until == "2026-04-22"
    assert device.release_date == "2018-10-26"
    assert device.page_url == "https://endoflife.date/iphone"

    software = info.software
    assert software.name == "iOS 17"
    assert software.security_updates == "ended"
    assert software.security_until == "2025-05-13"
    assert software.upgrades_ended is True
    assert software.latest_version == "17.7.7"
    assert software.photo_version == "17.2.1"
    assert software.behind_latest is True
    assert info.reason is None


def test_newest_ios_is_not_behind(fake):
    info = check("Apple", "iPhone 15 Pro", os("ios", "27.2.1"))
    assert info.device.security_updates == "yes"
    assert info.software.security_updates == "yes"
    assert info.software.behind_latest is False
    assert info.software.latest_date == "2026-11-09"


# --- 2. Exact names only ---------------------------------------------------
@pytest.mark.parametrize("make, model, name", [
    ("Apple", "iPhone 15 Pro", "iPhone 15 Pro"),
    ("Apple", "iphone  15  pro", "iPhone 15 Pro"),          # case and spaces
    ("Apple", "iPhone 15 Pro Max", "iPhone 15 Pro Max"),    # not "15 Pro"
    ("Apple", "iPhone SE (3rd generation)", "iPhone SE (3rd generation)"),
    ("Google", "Pixel 8", "Pixel 8"),
    ("samsung", "Galaxy S21 5G", "Samsung Galaxy S21 5G"),
    ("OnePlus", "OnePlus 12", "OnePlus 12"),
    ("OnePlus", "12R", "OnePlus 12R"),
])
def test_exact_names_match(fake, make, model, name):
    info = check(make, model)
    assert info.status == "found"
    assert info.device.name == name


@pytest.mark.parametrize("make, model", [
    ("Apple", "iPhone 15"),          # only "15 Pro" exists: no "close enough"
    ("Apple", "iPhone 15 Pro 5G"),
    ("samsung", "SM-G991B"),         # a model code: not translated
    ("OnePlus", "CPH2449"),
])
def test_no_fuzzy_matching(fake, make, model):
    info = check(make, model)
    assert info.status == "none"
    assert info.device is None
    assert "not a name endoflife.date lists" in info.reason


def test_pixel_upgrades_and_updates_dates(fake):
    device = check("Google", "Pixel 8").device
    assert device.security_until == "2030-10-01"
    assert device.upgrades_ended is False
    assert device.upgrades_until == "2030-10-01"


# --- 3. OS version lines ---------------------------------------------------
@pytest.mark.parametrize("version, name", [
    ("12.1", "Android 12.1"),        # its own line first
    ("12", "Android 12"),
    ("13", "Android 13"),
    ("8", "Android 8.0"),            # endoflife.date writes "8.0"
    ("8.0.0", "Android 8.0"),
])
def test_android_lines(fake, version, name):
    info = check("Xiaomi", "M2101K6G", os("android", version))
    assert info.status == "found"
    assert info.software.name == name
    assert info.software.security_updates == "ended"


def test_unknown_version_is_reported_not_guessed(fake):
    info = check(None, None, os("android", "29"))
    assert info.status == "none"
    assert info.software is None
    assert "does not list Android 29" in info.reason


# --- 4. Missing parts ------------------------------------------------------
def test_ipad_has_no_device_list_but_ipados_is_checked(fake):
    info = check("Apple", "iPad Air", os("ipados", "18.1"))
    assert info.status == "found"
    assert info.device is None
    assert info.software.name == "iPadOS 18"
    assert info.software.behind_latest is True
    assert "no device list for the Apple iPad Air" in info.reason
    assert "iphone" not in fake.products()


def test_maker_without_a_list(fake):
    info = check("OPPO", "CPH1809")
    assert info.status == "none"
    assert "no device list for the OPPO CPH1809" in info.reason
    assert "does not say which software version" in info.reason
    assert fake.requests == []


def test_brand_already_in_the_model_is_not_repeated(fake):
    # OPPO writes Make "OPPO" and Model "OPPO Reno10 5G".
    info = check("OPPO", "OPPO Reno10 5G")
    assert "no device list for the OPPO Reno10 5G." in info.reason
    assert "OPPO OPPO" not in info.reason


def test_found_phone_without_version_says_so(fake):
    info = check("Google", "Pixel 8")
    assert info.status == "found"
    assert info.software is None
    assert "does not say which software version" in info.reason


@pytest.mark.parametrize("make, model", [(None, None), ("Apple", None), (None, "iPhone XR"), ("  ", "  ")])
def test_nothing_to_check_is_skipped(fake, make, model):
    info = check(make, model)
    assert info.status == "skipped"
    assert fake.requests == []


# --- 5. Privacy ------------------------------------------------------------
def test_only_the_product_name_is_requested(fake):
    check("Apple", "iPhone XR", os("ios", "17.2.1"))
    assert fake.products() == ["iphone", "ios"]
    for request in fake.requests:
        assert request.method == "GET"
        assert request.url.host == "endoflife.date"
        assert not request.url.query                     # no parameters at all
        sent = str(request.url) + json.dumps(dict(request.headers))
        assert "XR" not in sent
        assert "17.2" not in sent


# --- 6. Kept lists ---------------------------------------------------------
def test_lists_are_kept_for_a_day(fake):
    check("Apple", "iPhone XR", os("ios", "17.2.1"))
    check("Apple", "iPhone 15 Pro", os("ios", "27.2.1"))   # other model, same lists
    assert fake.products() == ["iphone", "ios"]


def test_old_lists_are_fetched_again(fake, monkeypatch):
    monkeypatch.setattr(eol, "CACHE_TTL_S", 0.0)
    check("Apple", "iPhone XR")
    check("Apple", "iPhone XR")
    assert fake.products() == ["iphone", "iphone"]


def test_failures_are_not_kept(monkeypatch):
    down = FakeEol(status=503)
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(down))
    assert check("Apple", "iPhone XR").status == "unavailable"

    up = FakeEol()
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(up))
    assert check("Apple", "iPhone XR").status == "found"


# --- 7. Down, nonsense, odd values ----------------------------------------
@pytest.mark.parametrize("server", [
    FakeEol(status=503),
    FakeEol(status=404),
    FakeEol(body="<html>not json</html>"),
    FakeEol(body=json.dumps({"result": "nope"})),
    FakeEol(body=json.dumps([1, 2, 3])),
])
def test_bad_answers_are_unavailable(monkeypatch, server):
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(server))
    info = check("Apple", "iPhone XR", os("ios", "17.2.1"))
    assert info.status == "unavailable"
    assert "did not answer" in info.reason


def test_default_fake_internet_is_down():
    """conftest.py's fake answers 503: no test reaches the real site."""
    assert check("Apple", "iPhone XR").status == "unavailable"


def test_one_part_down_keeps_the_other(monkeypatch):
    lists = {k: v for k, v in LISTS.items() if k != "ios"}      # iOS list "missing" (404)
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(FakeEol(lists=lists)))
    info = check("Apple", "iPhone XR", os("ios", "17.2.1"))
    assert info.status == "found"
    assert info.device is not None and info.software is None
    assert "did not answer for the software" in info.reason


def test_odd_values_are_dropped(monkeypatch):
    lists = {
        "iphone": [
            {"label": 12345},                                   # not text: skipped
            {"label": "XR\x00"},                                # control sign: skipped
            {"label": "XR", "isEol": "yes", "eolFrom": "2026-13-45",
             "releaseDate": "soon", "isEoas": "no", "latest": {"name": "<script>", "date": "x"}},
        ],
        "ios": [{"name": "17", "isEol": False, "latest": {"name": "17.7.7; DROP", "date": "2025-02-30"}}],
    }
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(FakeEol(lists=lists)))
    info = check("Apple", "iPhone XR", os("ios", "17.2.1"))

    device = info.device
    assert device.name == "iPhone XR"
    assert device.security_updates == "unknown"     # "yes" is not true/false
    assert device.security_until is None            # month 13 is not a date
    assert device.release_date is None
    assert device.upgrades_ended is None
    assert device.latest_version is None

    software = info.software
    assert software.latest_version is None          # not a version number
    assert software.latest_date is None             # 30 February
    assert software.behind_latest is None           # nothing to compare with


def test_huge_lists_are_not_believed(monkeypatch):
    lists = {"iphone": [release(str(i)) for i in range(eol.MAX_RELEASES + 1)]}
    monkeypatch.setattr(eol, "_transport", httpx.MockTransport(FakeEol(lists=lists)))
    assert check("Apple", "iPhone XR").status == "unavailable"


# --- 8. Switched off -------------------------------------------------------
def test_switched_off_sends_nothing(fake, monkeypatch):
    off = Settings(_env_file=None, device_support_enabled=False)
    monkeypatch.setattr(eol, "get_settings", lambda: off)
    info = check("Apple", "iPhone XR", os("ios", "17.2.1"))
    assert info.status == "disabled"
    assert info.device is None and info.software is None
    assert fake.requests == []


def test_list_address_comes_from_the_settings(fake, monkeypatch):
    other = Settings(_env_file=None, endoflife_api_url="https://mirror.example/eol/{product}.json")
    monkeypatch.setattr(eol, "get_settings", lambda: other)
    check("Apple", "iPhone XR")
    assert str(fake.requests[0].url) == "https://mirror.example/eol/iphone.json"
