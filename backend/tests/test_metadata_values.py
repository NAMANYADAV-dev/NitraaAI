"""
test_metadata_values.py  -  tests for readable values and time zones in
the metadata tool (metadata.py).

WHAT IT CHECKS:
    1. Fractions in EXIF are shown the way a person (and exiftool) reads
       them: FNumber 17/10 -> "1.7", FocalLength -> "5.6 mm",
       ShutterSpeedValue (APEX) -> "1/100", GPS -> 31 deg 37' 12.60" ...
    2. Text tags (Make, Model ...) are left exactly as they are.
    3. Dates get their time zone (OffsetTime tags) when one is written, and
       a fake "offset" is ignored.
    4. A time zone on only ONE of the two dates does not cause a false
       "Saved again after it was taken" finding.

    The test photo is built in memory with Pillow, like a phone would write it.
    Run with:   uv run pytest
"""

import io

from PIL import Image
from PIL.TiffImagePlugin import IFDRational as R

from app.services.forensics.metadata import analyze_metadata

SAVED_AGAIN = "Saved again after it was taken"

# Tag numbers (from the EXIF standard), named so the tests read clearly.
MAKE, MODEL, DATETIME, X_RESOLUTION = 0x010F, 0x0110, 0x0132, 0x011A
EXIF_IFD, GPS_IFD = 0x8769, 0x8825
EXPOSURE_TIME, F_NUMBER, FOCAL_LENGTH = 0x829A, 0x829D, 0x920A
SHUTTER_SPEED, APERTURE, EXPOSURE_BIAS = 0x9201, 0x9202, 0x9204
DATE_TAKEN, OFFSET_TIME, OFFSET_TIME_ORIGINAL = 0x9003, 0x9010, 0x9011


def phone_photo(exif_values=None, offsets=("+05:30", "+05:30"), taken="2026:11:30 18:42:07",
                saved="2026:11:30 18:42:07", gps=True) -> bytes:
    """A small JPEG with EXIF like a phone writes. `offsets` is
    (OffsetTime for "saved", OffsetTimeOriginal for "taken"); None = not written."""
    exif = Image.Exif()
    exif[MAKE], exif[MODEL], exif[DATETIME] = "OPPO", "CPH2387", saved
    exif[X_RESOLUTION] = R(72, 1)

    sub = exif.get_ifd(EXIF_IFD)
    sub[DATE_TAKEN] = taken
    if offsets[0]:
        sub[OFFSET_TIME] = offsets[0]
    if offsets[1]:
        sub[OFFSET_TIME_ORIGINAL] = offsets[1]
    for tag, value in (exif_values or {}).items():
        sub[tag] = value

    if gps:
        g = exif.get_ifd(GPS_IFD)
        g[1], g[3] = "N", "E"
        g[2] = (R(31, 1), R(37, 1), R(126, 10))   # 31 deg 37' 12.6"
        g[4] = (R(74, 1), R(52, 1), R(30, 1))
        g[6] = R(21250, 100)                     # altitude 212.5 m

    buffer = io.BytesIO()
    Image.new("RGB", (64, 48)).save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def titles(result) -> list[str]:
    return [finding.title for finding in result.findings]


# ---------------------------------------------------------- readable values --
def test_camera_values_are_readable():
    result = analyze_metadata(phone_photo({
        EXPOSURE_TIME: R(1, 100),
        F_NUMBER: R(17, 10),
        FOCAL_LENGTH: R(5580, 1000),
        SHUTTER_SPEED: R(6643, 1000),   # APEX: 1 / 2^6.643 = 1/100 s
        APERTURE: R(153, 100),          # APEX: 2^(1.53/2) = f/1.7
        EXPOSURE_BIAS: R(0, 1),
    }))
    tags = result.tags
    assert tags["EXIF ExposureTime"] == "1/100"
    assert tags["EXIF FNumber"] == "1.7"
    assert tags["EXIF FocalLength"] == "5.6 mm"
    assert tags["EXIF ShutterSpeedValue"] == "1/100"
    assert tags["EXIF ApertureValue"] == "1.7"
    assert tags["EXIF ExposureBiasValue"] == "0"
    assert tags["Image XResolution"] == "72"


def test_long_exposure_and_exposure_bias():
    result = analyze_metadata(phone_photo({EXPOSURE_TIME: R(2, 1), EXPOSURE_BIAS: R(-4, 3)}))
    assert result.tags["EXIF ExposureTime"] == "2"
    assert result.tags["EXIF ExposureBiasValue"] == "-1.3"


def test_gps_values_are_readable():
    tags = analyze_metadata(phone_photo()).tags
    assert tags["GPS GPSLatitude"] == "31 deg 37' 12.60\""
    assert tags["GPS GPSLongitude"] == "74 deg 52' 30.00\""
    assert tags["GPS GPSAltitude"] == "212.5 m"


def test_gps_position_is_still_correct():
    # Readable text must not change the GPS numbers the map link uses.
    gps = analyze_metadata(phone_photo()).gps
    assert gps.latitude == 31.620167      # 31 + 37/60 + 12.6/3600
    assert gps.longitude == 74.875


def test_text_tags_are_unchanged():
    tags = analyze_metadata(phone_photo()).tags
    assert tags["Image Make"] == "OPPO"
    assert tags["Image Model"] == "CPH2387"
    assert tags["EXIF DateTimeOriginal"] == "2026:11:30 18:42:07"


def test_broken_fraction_does_not_crash():
    # A hostile file can write 1/0. It must not crash the analysis.
    result = analyze_metadata(phone_photo({F_NUMBER: R(1, 0)}))
    assert result.has_exif is True
    assert "EXIF FNumber" in result.tags


# ----------------------------------------------------------------- time zones --
def test_dates_show_their_time_zone():
    result = analyze_metadata(phone_photo(saved="2026:12:01 09:00:00", offsets=("+01:00", "+05:30")))
    assert result.taken_at == "2026-11-30 18:42:07 +05:30"
    assert result.modified_at == "2026-12-01 09:00:00 +01:00"
    assert f"Taken on {result.taken_at}" in titles(result)


def test_no_time_zone_written():
    result = analyze_metadata(phone_photo(offsets=(None, None)))
    assert result.taken_at == "2026-11-30 18:42:07"


def test_fake_time_zone_is_ignored():
    # Only a real offset like "+05:30" is added; any other text is not.
    result = analyze_metadata(phone_photo(offsets=(None, "<b>hi</b>")))
    assert result.taken_at == "2026-11-30 18:42:07"


def test_time_zone_on_one_date_is_not_a_resave():
    # Same clock time, zone written only for "taken": not saved again.
    result = analyze_metadata(phone_photo(offsets=(None, "+05:30")))
    assert result.taken_at != result.modified_at
    assert SAVED_AGAIN not in titles(result)


def test_real_resave_is_still_found():
    result = analyze_metadata(phone_photo(saved="2026:12:01 09:00:00"))
    assert SAVED_AGAIN in titles(result)
