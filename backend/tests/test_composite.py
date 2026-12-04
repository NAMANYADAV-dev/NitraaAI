"""
test_composite.py  -  tests for the "Composite" group (composite.py).

WHAT IT CHECKS:
    1. Every composite value is worked out correctly for a phone-like photo
       (image size, megapixels, aperture, shutter, full dates, GPS, 35 mm
       equivalent, field of view, light value, circle of confusion,
       hyperfocal distance).
    2. Fallbacks: APEX ApertureValue / ShutterSpeedValue are used when
       FNumber / ExposureTime are missing; EXIF size when the header has none.
    3. Lines are left out when their inputs are missing (no sub-seconds and
       no time zone -> no full date; no 35 mm tag -> no field of view).
    4. Nonsense values (1/0, zero, negative, fake time zone) never crash and
       never produce a value.
    5. A PNG with no EXIF still gets Image Size and Megapixels.

    Run with:   uv run pytest
"""

import io

import exifread
from PIL import Image
from PIL.TiffImagePlugin import IFDRational as R

from app.services.forensics.composite import compute_composite
from app.services.forensics.file_structure import FileStructureResult
from app.services.forensics.metadata import analyze_metadata

# Tag numbers from the EXIF standard.
EXIF_IFD, GPS_IFD = 0x8769, 0x8825
MAKE, DATETIME = 0x010F, 0x0132
EXPOSURE_TIME, F_NUMBER, ISO = 0x829A, 0x829D, 0x8827
SHUTTER_SPEED, APERTURE = 0x9201, 0x9202
FOCAL_LENGTH, FOCAL_35 = 0x920A, 0xA405
EXIF_WIDTH, EXIF_HEIGHT = 0xA002, 0xA003
DATE_TAKEN, DATE_DIGITIZED = 0x9003, 0x9004
OFFSET_TIME, OFFSET_ORIGINAL = 0x9010, 0x9011
SUBSEC_ORIGINAL = 0x9291

# A phone photo: f/1.7, 1/100 s, ISO 100, 5.58 mm lens = 26 mm equivalent.
PHONE = {
    EXPOSURE_TIME: R(1, 100), F_NUMBER: R(17, 10), ISO: 100,
    FOCAL_LENGTH: R(5580, 1000), FOCAL_35: 26,
    DATE_TAKEN: "2026:11:30 18:42:07", SUBSEC_ORIGINAL: "123", OFFSET_ORIGINAL: "+05:30",
    OFFSET_TIME: "+05:30",
}


def photo(exif_values=None, size=(4000, 3000), gps=True, below_sea=False) -> bytes:
    exif = Image.Exif()
    exif[MAKE], exif[DATETIME] = "OPPO", "2026:11:30 18:42:07"
    sub = exif.get_ifd(EXIF_IFD)
    for tag, value in (PHONE if exif_values is None else exif_values).items():
        sub[tag] = value
    if gps:
        g = exif.get_ifd(GPS_IFD)
        g[1], g[3] = "S", "W"
        g[2] = (R(31, 1), R(37, 1), R(126, 10))
        g[4] = (R(74, 1), R(52, 1), R(30, 1))
        g[5] = b"\x01" if below_sea else b"\x00"
        g[6] = R(21250, 100)
    buffer = io.BytesIO()
    Image.new("RGB", size).save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def composite(data: bytes) -> dict[str, str]:
    return analyze_metadata(data).composite


# ------------------------------------------------------------- phone photo --
def test_phone_photo_composite_values():
    c = composite(photo())
    assert c["Image Size"] == "4000x3000"
    assert c["Megapixels"] == "12.0"
    assert c["Aperture"] == "1.7"
    assert c["Shutter Speed"] == "1/100"
    assert c["Date/Time Original"] == "2026:11:30 18:42:07.123+05:30"
    assert c["Modify Date"] == "2026:11:30 18:42:07+05:30"
    assert c["Focal Length"] == "5.6 mm (35 mm equivalent: 26.0 mm)"
    assert c["Scale Factor To 35 mm Equivalent"] == "4.7"
    assert c["Field Of View"] == "69.4 deg"
    # LV = log2(1.7^2 / (1/100)) - log2(100/100) = 8.17
    assert c["Light Value"] == "8.2"
    assert c["Circle Of Confusion"] == "0.006 mm"
    assert c["Hyperfocal Distance"] == "2.84 m"


def test_gps_position_and_altitude():
    c = composite(photo())
    assert c["GPS Position"] == "31 deg 37' 12.60\" S, 74 deg 52' 30.00\" W"
    assert c["GPS Altitude"] == "212.5 m Above Sea Level"
    assert composite(photo(below_sea=True))["GPS Altitude"] == "212.5 m Below Sea Level"


def test_iso_changes_light_value():
    # Same exposure at ISO 400 means a scene 2 stops darker.
    c = composite(photo({**PHONE, ISO: 400}))
    assert c["Light Value"] == "6.2"


# --------------------------------------------------------------- fallbacks --
def test_apex_fallbacks():
    # No FNumber / ExposureTime: use APEX ApertureValue / ShutterSpeedValue.
    c = composite(photo({APERTURE: R(153, 100), SHUTTER_SPEED: R(6643, 1000)}))
    assert c["Aperture"] == "1.7"
    assert c["Shutter Speed"] == "1/100"


def test_exif_size_used_when_header_has_none():
    exif = Image.Exif()
    exif.get_ifd(EXIF_IFD)[EXIF_WIDTH] = 640
    exif.get_ifd(EXIF_IFD)[EXIF_HEIGHT] = 480
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buffer, "JPEG", exif=exif)
    raw_tags = exifread.process_file(io.BytesIO(buffer.getvalue()), details=False)
    c = compute_composite(raw_tags, FileStructureResult())  # empty header result
    assert c["Image Size"] == "640x480"
    assert c["Megapixels"] == "0.307"


# --------------------------------------------------- lines that are left out --
def test_missing_inputs_leave_lines_out():
    # Only a date: no sub-seconds and no time zone, no lens, no exposure.
    c = composite(photo({DATE_TAKEN: "2026:11:30 18:42:07"}, gps=False))
    for name in ("Date/Time Original", "Modify Date", "Aperture", "Shutter Speed", "Focal Length",
                 "Field Of View", "Light Value", "Circle Of Confusion", "GPS Position"):
        assert name not in c
    assert c["Image Size"] == "4000x3000"


def test_focal_length_without_35mm_equivalent():
    c = composite(photo({FOCAL_LENGTH: R(50, 1)}))
    assert c["Focal Length"] == "50 mm"
    assert "Field Of View" not in c
    assert "Scale Factor To 35 mm Equivalent" not in c


# --------------------------------------------------------- nonsense values --
def test_nonsense_values_are_dropped():
    c = composite(photo({
        F_NUMBER: R(1, 0),          # divide by zero
        EXPOSURE_TIME: R(-5, 1),    # negative time
        FOCAL_LENGTH: R(0, 1),      # zero lens
        FOCAL_35: 26,
        DATE_TAKEN: "not a date",
        OFFSET_ORIGINAL: "<script>",
        SUBSEC_ORIGINAL: "12abc",
    }))
    for name in ("Aperture", "Shutter Speed", "Focal Length", "Light Value",
                 "Scale Factor To 35 mm Equivalent", "Hyperfocal Distance", "Date/Time Original"):
        assert name not in c


def test_fake_time_zone_and_subseconds_are_ignored():
    c = composite(photo({DATE_TAKEN: "2026:11:30 18:42:07", SUBSEC_ORIGINAL: "45", OFFSET_ORIGINAL: "IST"}))
    assert c["Date/Time Original"] == "2026:11:30 18:42:07.45"


# ---------------------------------------------------------------- no EXIF --
def test_png_without_exif_still_has_size():
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30)).save(buffer, "PNG")
    c = composite(buffer.getvalue())
    assert c == {"Image Size": "40x30", "Megapixels": "0.001"}
