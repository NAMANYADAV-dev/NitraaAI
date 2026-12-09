"""
test_exif_gps.py  -  tests for the GPS-from-EXIF tool (location/exif_gps.py).

WHAT IT CHECKS:
    1. Everything in a full GPS block is read: position (with N/S/E/W
       signs), altitude (also below sea level), camera direction,
       accuracy, GPS time, camera time, and the OpenStreetMap link.
    2. GPS clock vs camera clock, WITH a time zone written:
         same time / a few minutes apart  -> no finding
         3 hours apart                    -> LOW
         2 days apart                     -> MEDIUM
    3. Without a time zone: a whole time zone apart is fine (and the zone
       is worked out, e.g. +05:30); 7 minutes off any zone -> LOW; a stale
       fix of whole hours cannot be told from a time zone (honest limit).
    4. A GPS block with 0, 0 or an out-of-range position -> INFO, no pin.
    5. Altitude no place on land has -> LOW; the Dead Sea shore is fine.
    6. No GPS block, missing GPS time, broken files: no findings, no crash.
    7. The privacy warning is NOT repeated here (it is the metadata tool's).
    8. Pillow reads the tags; exifread is the backup. Every test photo is
       read by BOTH, and the results must be the same. (The test photos
       are written with Pillow, so a Pillow bug could hide itself if only
       Pillow read them; exifread is a separate reader.)
    9. /api/analyze returns it in `gps`, with the address from a FAKE
       Nominatim (never the real one): only the rounded position is sent,
       a photo without a position sends nothing, and a Nominatim that is
       down still gives a normal answer.

    Test photos are tiny JPEGs with EXIF written by Pillow: the main one
    is "taken" at the Golden Temple, Amritsar, on 2026-11-30 at 18:42:07
    India time (+05:30) = 13:12:07 UTC.
    Run with:   uv run pytest
"""

import io

import httpx
import pytest
from PIL import Image

from app.services.location import exif_gps, nominatim
from app.services.location.exif_gps import analyze_gps

LOW, MEDIUM, INFO = "low", "medium", "info"
DISAGREE = "GPS time and camera time disagree"

# GPS IFD tag numbers (EXIF standard).
LAT_REF, LAT, LON_REF, LON, ALT_REF, ALT, TIME = 1, 2, 3, 4, 5, 6, 7
DIR_REF, DIR, DATE, ACCURACY = 16, 17, 29, 31

GOLDEN_TEMPLE = {
    LAT_REF: "N", LAT: (31.0, 37.0, 12.6),     # 31.620167
    LON_REF: "E", LON: (74.0, 52.0, 30.0),     # 74.875
    ALT_REF: 0, ALT: 212.5,
    DIR_REF: "T", DIR: 135.0,
    DATE: "2026:11:30", TIME: (13.0, 12.0, 7.0),
    ACCURACY: 4.8,
}


# ------------------------------------------------------------------ helpers --
def photo(gps: dict | None = GOLDEN_TEMPLE, taken: str | None = "2026:11:30 18:42:07", zone: str | None = "+05:30") -> bytes:
    """A tiny JPEG with a camera date, time zone and GPS block."""
    exif = Image.Exif()
    camera = exif.get_ifd(0x8769)             # EXIF sub-block
    if taken:
        camera[0x9003] = taken                # DateTimeOriginal
    if zone:
        camera[0x9011] = zone                 # OffsetTimeOriginal
    if gps is not None:
        exif.get_ifd(0x8825).update(gps)      # GPS sub-block
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 120, 150)).save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def with_gps(**changes) -> dict:
    """The Golden Temple block with some tags changed (by tag number)."""
    block = dict(GOLDEN_TEMPLE)
    for key, value in changes.items():
        block[globals()[key]] = value
    return block


def titles(result) -> list[tuple[str, str]]:
    return [(f.severity.value, f.title) for f in result.findings]


# ------------------------------------------------------ reading the block --
def test_full_gps_block_is_read():
    result = analyze_gps(photo())
    assert result.has_gps_block
    assert (result.latitude, result.longitude) == (31.620167, 74.875)
    assert result.altitude_m == 212.5
    assert result.direction_deg == 135.0 and result.direction_ref == "true north"
    assert result.accuracy_m == 4.8
    assert result.gps_time_utc == "2026-11-30 13:12:07 UTC"
    assert result.camera_time == "2026-11-30 18:42:07 +05:30"
    assert result.map_url == (
        "https://www.openstreetmap.org/?mlat=31.620167&mlon=74.875#map=16/31.620167/74.875"
    )
    assert result.clocks_agree is True and result.clock_difference_min == 0
    assert result.findings == []


def test_south_west_and_below_sea_level():
    result = analyze_gps(photo(with_gps(LAT_REF="S", LON_REF="W", ALT_REF=1, ALT=420.0)))
    assert (result.latitude, result.longitude) == (-31.620167, -74.875)
    assert result.altitude_m == -420.0          # Dead Sea shore level: possible
    assert result.findings == []


def test_privacy_warning_is_not_repeated():
    """The metadata tool already warns that the photo carries its location."""
    assert all("contains its GPS location" not in f.title for f in analyze_gps(photo()).findings)


# ------------------------------------------- clocks, time zone written --
def test_few_minutes_apart_is_fine():
    result = analyze_gps(photo(with_gps(TIME=(13.0, 5.0, 0.0))))     # fix 7 min before the shot
    assert result.clocks_agree and result.clock_difference_min == 7.1
    assert result.findings == []


def test_three_hours_apart_is_low():
    result = analyze_gps(photo(with_gps(TIME=(10.0, 12.0, 7.0))))
    assert result.clocks_agree is False and result.clock_difference_min == 180
    assert titles(result) == [(LOW, DISAGREE)]
    detail = result.findings[0].detail
    assert "3 hours apart" in detail and "old GPS fix" in detail
    assert result.findings[0].evidence["difference_min"] == 180


def test_two_days_apart_is_medium():
    result = analyze_gps(photo(with_gps(DATE="2026:11:28")))
    assert result.clock_difference_min == 2 * 24 * 60
    assert titles(result) == [(MEDIUM, DISAGREE)]
    assert "2 days apart" in result.findings[0].detail
    assert "another occasion" in result.findings[0].detail


def test_gps_after_the_shot_counts_too():
    result = analyze_gps(photo(with_gps(TIME=(15.0, 12.0, 7.0))))   # 2 h AFTER
    assert result.clock_difference_min == -120
    assert titles(result) == [(LOW, DISAGREE)]


# ----------------------------------------------- clocks, no time zone --
def test_no_zone_whole_zone_apart_is_fine_and_zone_is_worked_out():
    result = analyze_gps(photo(zone=None))
    assert result.clocks_agree and result.inferred_zone == "+05:30"
    assert result.camera_time == "2026-11-30 18:42:07"
    assert result.findings == []


def test_no_zone_seven_minutes_off_any_zone_is_low():
    result = analyze_gps(photo(with_gps(TIME=(13.0, 49.0, 7.0)), zone=None))
    assert result.clocks_agree is False and result.inferred_zone is None
    assert titles(result) == [(LOW, DISAGREE)]
    assert "7 minutes off any real time zone" in result.findings[0].detail


def test_no_zone_stale_fix_of_whole_hours_looks_like_a_zone():
    """Honest limit: 2 hours stale with no zone written = "zone +07:30"."""
    result = analyze_gps(photo(with_gps(TIME=(11.0, 12.0, 7.0)), zone=None))
    assert result.clocks_agree and result.inferred_zone == "+07:30"
    assert result.findings == []


def test_clocks_not_compared_without_both_times():
    no_gps_time = {k: v for k, v in GOLDEN_TEMPLE.items() if k not in (DATE, TIME)}
    for result in (analyze_gps(photo(no_gps_time)), analyze_gps(photo(taken=None))):
        assert result.clocks_agree is None and result.clock_difference_min is None
        assert result.findings == []
        assert result.latitude == 31.620167          # the position is still read


# ---------------------------------------------------- bad positions --
def test_zero_zero_position_has_no_pin():
    result = analyze_gps(photo(with_gps(LAT=(0.0, 0.0, 0.0), LON=(0.0, 0.0, 0.0))))
    assert result.has_gps_block and result.latitude is None and result.map_url is None
    assert titles(result) == [(INFO, "GPS block has no usable position")]


def test_out_of_range_position_has_no_pin():
    result = analyze_gps(photo(with_gps(LAT=(95.0, 0.0, 0.0))))
    assert result.latitude is None
    assert titles(result) == [(INFO, "GPS block has no usable position")]


def test_impossible_altitude_is_low():
    for alt_ref, altitude in ((0, 15000.0), (1, 900.0)):
        result = analyze_gps(photo(with_gps(ALT_REF=alt_ref, ALT=altitude)))
        assert titles(result) == [(LOW, "GPS altitude is not possible on the ground")]


# ------------------------------------------------------- nothing to read --
def test_no_gps_block():
    result = analyze_gps(photo(gps=None))
    assert not result.has_gps_block and result.findings == []
    assert result.latitude is None and result.camera_time is None


def test_broken_and_non_jpeg_files():
    for data in (b"\xff\xd8\xff\xe1 garbage", b"not an image at all", b""):
        result = analyze_gps(data)
        assert not result.has_gps_block and result.findings == []
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30)).save(buffer, "PNG")
    assert not analyze_gps(buffer.getvalue()).has_gps_block


# ---------------------------------------------------- the two readers --
SAMPLES = {
    "full block": lambda: photo(),
    "south west, below sea level": lambda: photo(with_gps(LAT_REF="S", LON_REF="W", ALT_REF=1, ALT=420.0)),
    "3 hours apart": lambda: photo(with_gps(TIME=(10.0, 12.0, 7.0))),
    "2 days apart": lambda: photo(with_gps(DATE="2026:11:28")),
    "no time zone": lambda: photo(zone=None),
    "0, 0": lambda: photo(with_gps(LAT=(0.0, 0.0, 0.0), LON=(0.0, 0.0, 0.0))),
    "too high": lambda: photo(with_gps(ALT=15000.0)),
}


def test_pillow_is_the_reader():
    assert analyze_gps(photo()).reader == "pillow"


@pytest.mark.parametrize("name", SAMPLES)
def test_both_readers_give_the_same_answer(name, monkeypatch):
    data = SAMPLES[name]()
    with_pillow = analyze_gps(data)

    def pillow_fails(_data):
        raise OSError("pretend Pillow cannot open this file")

    monkeypatch.setattr(exif_gps, "_read_pillow", pillow_fails)
    with_exifread = analyze_gps(data)

    assert with_pillow.reader == "pillow" and with_exifread.reader == "exifread"
    assert with_exifread.model_dump(exclude={"reader"}) == with_pillow.model_dump(exclude={"reader"})


def test_backup_reader_is_used_when_pillow_finds_no_gps(monkeypatch):
    monkeypatch.setattr(exif_gps, "_read_pillow", lambda _data: None)
    result = analyze_gps(photo())
    assert result.reader == "exifread" and result.latitude == 31.620167


# -------------------------------------------------------------------- API --
NOMINATIM_ANSWER = {
    "osm_type": "node", "osm_id": 11807309058, "name": "Harmandir Sahib",
    "display_name": "Harmandir Sahib, Golden Temple Road, Amritsar, Punjab, 143001, India",
    "address": {"road": "Golden Temple Road", "city": "Amritsar", "state": "Punjab", "country": "India", "country_code": "in"},
}


@pytest.fixture
def fake_nominatim(monkeypatch):
    """A fake Nominatim for the API tests; the list collects its requests."""
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=NOMINATIM_ANSWER)

    monkeypatch.setattr(nominatim, "_transport", httpx.MockTransport(answer))
    return requests


def upload(client, data: bytes) -> dict:
    response = client.post("/api/analyze", files={"file": ("photo.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    return response.json()


def test_api_returns_gps_with_its_address(client, fake_nominatim):
    gps = upload(client, photo())["gps"]
    assert gps["reader"] == "pillow"
    assert (gps["latitude"], gps["longitude"]) == (31.620167, 74.875)
    assert gps["clocks_agree"] is True
    address = gps["address"]
    assert address["status"] == "found"
    assert (address["place_name"], address["city"], address["country_code"]) == ("Harmandir Sahib", "Amritsar", "IN")
    assert address["attribution"] == "© OpenStreetMap contributors"
    # Only the rounded position left the server.
    [request] = fake_nominatim
    assert (request.url.params["lat"], request.url.params["lon"]) == ("31.620", "74.875")
    assert (address["sent_latitude"], address["sent_longitude"]) == (31.62, 74.875)


def test_api_no_position_sends_nothing(client, fake_nominatim):
    for data in (photo(gps=None), photo(with_gps(LAT=(0.0, 0.0, 0.0), LON=(0.0, 0.0, 0.0)))):
        gps = upload(client, data)["gps"]
        assert gps["latitude"] is None and gps["address"] is None
    assert fake_nominatim == []


def test_api_nominatim_down_still_answers(client):
    """conftest's default fake server answers 503."""
    body = upload(client, photo())
    assert body["gps"]["address"]["status"] == "unavailable"
    assert body["gps"]["latitude"] == 31.620167


def test_api_clock_finding_reaches_the_findings_list(client):
    body = upload(client, photo(with_gps(DATE="2026:11:28")))
    gps_findings = [f for f in body["findings"] if f["tool"] == "gps"]
    assert [(f["severity"], f["title"]) for f in gps_findings] == [(MEDIUM, DISAGREE)]
