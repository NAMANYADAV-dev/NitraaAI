"""
composite.py  -  Metadata upgrade: the "Composite" group (like exiftool's).

WHAT IT DOES:
    `compute_composite(raw, file)` works out facts that no single EXIF tag
    holds, by combining several tags, the same way exiftool's "Composite"
    group does:

        Image Size            4000x3000          (header, else EXIF)
        Megapixels            12.0
        Aperture              1.7                (FNumber, else ApertureValue)
        Shutter Speed         1/100              (ExposureTime, else ShutterSpeedValue)
        Date/Time Original    2026:11:30 18:42:07.123+05:30
                              (date + sub-seconds + time zone, also for
                               Create Date and Modify Date)
        GPS Position          31 deg 37' 12.60" N, 74 deg 52' 30.00" E
        GPS Altitude          212.5 m Above Sea Level
        Focal Length          5.6 mm (35 mm equivalent: 26.0 mm)
        Scale Factor To 35 mm 4.7
        Field Of View         69.4 deg
        Light Value           8.2
        Circle Of Confusion   0.006 mm
        Hyperfocal Distance   2.84 m

    It also holds the small helpers that turn EXIF fractions into readable
    text (1.7, 1/100, 31 deg 37' 12.60"); metadata.py uses them too.

WHY IT MATTERS FOR FORENSICS:
    - The values must fit together. A phone's 35 mm equivalent, sensor
      scale factor and light value fall in a narrow range for its model;
      nonsense (a phone lens with f/22 in bright daylight at ISO 6400)
      hints the numbers were typed in by hand.
    - Sub-seconds and the time zone pin the moment exactly, which matters
      when comparing photos of the same event.
    - Light Value says how bright the scene was: about 12-15 is sunshine,
      5-8 is indoors, below 3 is night. It should match what the picture
      shows.

SAFETY:
    Every input comes from the file and may be nonsense (zero, negative,
    1/0, huge). Each value is worked out on its own inside try/except, and
    a bad input only means that one line is left out.
"""

import math
import re
from typing import Any

from app.services.forensics.file_structure import FileStructureResult

# Diagonal of a full-frame 35 mm picture (36 x 24 mm), in mm.
FULL_FRAME_DIAGONAL = math.hypot(36, 24)


# ---------------------------------------------------------------------------
# Readable-number helpers (shared with metadata.py)
# ---------------------------------------------------------------------------
def fmt_num(value: float, decimals: int = 1) -> str:
    """1.70 -> "1.7", 72.0 -> "72", 5.58 -> "5.6"."""
    text = f"{value:.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def fmt_exposure(seconds: float) -> str:
    """Short exposures as a fraction (1/100), long ones as a number (2)."""
    if 0 < seconds < 0.25001:
        return f"1/{round(1 / seconds)}"
    return fmt_num(seconds)


def fmt_dms(parts: list[float]) -> str:
    """GPS degrees/minutes/seconds: 31 deg 37' 12.60" (exiftool's style)."""
    d, m, s = parts
    return f"{int(d)} deg {int(m)}' {s:.2f}\""


# ---------------------------------------------------------------------------
# Reading raw exifread tags safely
# ---------------------------------------------------------------------------
def _number(raw: dict[str, Any], name: str) -> float | None:
    """First value of a tag as a positive, finite number, or None."""
    tag = raw.get(name)
    try:
        value = float(tag.values[0])
    except (AttributeError, IndexError, TypeError, ValueError, ZeroDivisionError):
        return None
    return value if math.isfinite(value) else None


def _numbers(raw: dict[str, Any], name: str) -> list[float] | None:
    tag = raw.get(name)
    try:
        values = [float(v) for v in tag.values]
    except (AttributeError, TypeError, ValueError, ZeroDivisionError):
        return None
    return values if all(math.isfinite(v) for v in values) else None


def _text(raw: dict[str, Any], name: str) -> str | None:
    tag = raw.get(name)
    if tag is None:
        return None
    text = str(tag).strip()
    return text or None


# ---------------------------------------------------------------------------
# One function per composite value. Each returns text or None.
# ---------------------------------------------------------------------------
def _image_size(raw: dict[str, Any], file: FileStructureResult) -> tuple[int, int] | None:
    if file.image_width and file.image_height:
        return file.image_width, file.image_height
    w, h = _number(raw, "EXIF ExifImageWidth"), _number(raw, "EXIF ExifImageLength")
    if w and h and w > 0 and h > 0:
        return int(w), int(h)
    return None


def _aperture(raw: dict[str, Any]) -> float | None:
    """The f-number: FNumber, or worked out from APEX ApertureValue."""
    f_number = _number(raw, "EXIF FNumber")
    if f_number and f_number > 0:
        return f_number
    apex = _number(raw, "EXIF ApertureValue")
    if apex is not None and abs(apex) < 64:
        return 2 ** (apex / 2)
    return None


def _shutter(raw: dict[str, Any]) -> float | None:
    """Exposure time in seconds: ExposureTime, or from APEX ShutterSpeedValue."""
    seconds = _number(raw, "EXIF ExposureTime")
    if seconds and seconds > 0:
        return seconds
    apex = _number(raw, "EXIF ShutterSpeedValue")
    if apex is not None and abs(apex) < 64:
        return 1 / 2 ** apex
    return None


_DATE = re.compile(r"\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}")
_SUBSEC = re.compile(r"\d{1,9}")
_OFFSET = re.compile(r"[+-]\d{2}:\d{2}")


def _full_date(raw: dict[str, Any], date_tag: str, subsec_tag: str, offset_tag: str) -> str | None:
    """Date + sub-seconds + time zone: "2026:11:30 18:42:07.123+05:30".
    Only made when the date is valid and there is something to add."""
    date = _text(raw, date_tag)
    if not date or not _DATE.fullmatch(date):
        return None
    subsec = _text(raw, subsec_tag)
    offset = _text(raw, offset_tag)
    subsec = subsec if subsec and _SUBSEC.fullmatch(subsec) else None
    offset = offset if offset and _OFFSET.fullmatch(offset) else None
    if not subsec and not offset:
        return None
    return date + (f".{subsec}" if subsec else "") + (offset or "")


def _gps_position(raw: dict[str, Any]) -> str | None:
    parts = []
    for axis, positive, negative in (("Latitude", "N", "S"), ("Longitude", "E", "W")):
        values = _numbers(raw, f"GPS GPS{axis}")
        if not values or len(values) != 3:
            return None
        ref = (_text(raw, f"GPS GPS{axis}Ref") or positive).upper()[:1]
        parts.append(f"{fmt_dms(values)} {negative if ref == negative else positive}")
    return ", ".join(parts)


def _gps_altitude(raw: dict[str, Any]) -> str | None:
    altitude = _number(raw, "GPS GPSAltitude")
    if altitude is None or altitude < 0:
        return None
    below = _number(raw, "GPS GPSAltitudeRef") == 1  # 1 = below sea level
    return f"{fmt_num(altitude)} m {'Below' if below else 'Above'} Sea Level"


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def compute_composite(raw: dict[str, Any], file: FileStructureResult) -> dict[str, str]:
    """All composite values that can be worked out, as readable text,
    in exiftool's order. Missing or nonsense inputs just leave a line out."""
    out: dict[str, str] = {}

    def put(name: str, make) -> None:
        try:
            value = make()
        except (ArithmeticError, ValueError, TypeError):
            return
        if value:
            out[name] = value

    size = _image_size(raw, file)
    aperture = _aperture(raw)
    shutter = _shutter(raw)
    focal = _number(raw, "EXIF FocalLength")
    focal_35 = _number(raw, "EXIF FocalLengthIn35mmFilm")
    iso = _number(raw, "EXIF ISOSpeedRatings")
    focal = focal if focal and 0 < focal < 10000 else None
    focal_35 = focal_35 if focal_35 and 0 < focal_35 < 10000 else None
    # How many times smaller the sensor is than full frame (phones: 4-7).
    scale = focal_35 / focal if focal and focal_35 else None

    put("Image Size", lambda: f"{size[0]}x{size[1]}" if size else None)
    # 12.0 for a phone photo; under 1 megapixel keep 3 decimals (0.307, 0.001).
    put("Megapixels", lambda: (
        (f"{size[0] * size[1] / 1e6:.1f}" if size[0] * size[1] >= 1_000_000 else f"{size[0] * size[1] / 1e6:.3f}")
        if size else None))
    put("Aperture", lambda: fmt_num(aperture) if aperture else None)
    put("Shutter Speed", lambda: fmt_exposure(shutter) if shutter else None)
    put("Date/Time Original", lambda: _full_date(
        raw, "EXIF DateTimeOriginal", "EXIF SubSecTimeOriginal", "EXIF OffsetTimeOriginal"))
    put("Create Date", lambda: _full_date(
        raw, "EXIF DateTimeDigitized", "EXIF SubSecTimeDigitized", "EXIF OffsetTimeDigitized"))
    put("Modify Date", lambda: _full_date(
        raw, "Image DateTime", "EXIF SubSecTime", "EXIF OffsetTime"))
    put("GPS Position", lambda: _gps_position(raw))
    put("GPS Altitude", lambda: _gps_altitude(raw))
    put("Focal Length", lambda: (
        f"{fmt_num(focal)} mm" + (f" (35 mm equivalent: {focal_35:.1f} mm)" if focal_35 else "")
        if focal else None))
    put("Scale Factor To 35 mm Equivalent", lambda: fmt_num(scale) if scale else None)
    # Horizontal field of view of the 35 mm equivalent lens (36 mm wide).
    put("Field Of View", lambda: (
        f"{math.degrees(2 * math.atan(36 / (2 * focal_35))):.1f} deg" if focal_35 else None))
    # Light Value: scene brightness at ISO 100. LV = log2(N^2 / t) - log2(ISO / 100).
    put("Light Value", lambda: (
        f"{math.log2(aperture ** 2 / shutter) - math.log2((iso or 100) / 100):.1f}"
        if aperture and shutter and (iso is None or iso > 0) else None))
    # Circle of confusion: the blur size still seen as sharp, scaled to this sensor.
    coc = FULL_FRAME_DIAGONAL / (scale * 1440) if scale else None
    put("Circle Of Confusion", lambda: f"{coc:.3f} mm" if coc else None)
    # Hyperfocal distance: focus here and everything from half of it to infinity is sharp.
    put("Hyperfocal Distance", lambda: (
        f"{focal ** 2 / (aperture * coc) / 1000:.2f} m" if focal and aperture and coc else None))

    return out
