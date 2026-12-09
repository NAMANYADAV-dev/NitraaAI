"""
exif_gps.py  -  Phase 5 tool: GPS from EXIF (where and when the phone's
GPS says the photo was taken), for the map on the website.

WHAT IT DOES:
    `analyze_gps(data)` returns a GpsResult with everything the GPS block
    holds, ready for a map, plus findings from its own checks.

WHAT A GPS BLOCK HOLDS (phones write most of these):
    position     latitude / longitude          -> the map pin
    altitude     metres above (or below) sea level
    direction    compass bearing the camera pointed at (0 = north)
    accuracy     how far off the position may be, in metres
    GPS clock    date and time of the fix, ALWAYS in UTC (world time),
                 from the satellites - not from the phone's own clock

THE CHECKS:
    1. GPS clock vs camera clock. The photo's "taken" time comes from the
       phone's clock in local time. Turned into UTC (using the time zone
       the phone wrote, OffsetTimeOriginal), it should match the GPS clock
       within a few minutes. When they disagree:
         - by up to a day: LOW. Usually an old GPS fix the phone reused
           (indoors, no signal), but also what a hand-edited date or a
           location copied from another photo looks like.
         - by more than a day: MEDIUM. The location or the date most likely
           comes from another occasion.
       Without a time zone, the two can only differ by a whole time zone
       (a multiple of 15 minutes, at most 14 hours). Any gap is at most
       7.5 minutes from a whole quarter-hour, so this case uses a tighter
       slack (3 minutes) and can only catch gaps of 3-7.5 minutes off a
       quarter-hour: a stale fix of whole hours looks like a time zone.
       The website says so.
    2. A GPS block with no usable position (0, 0 or out of range): INFO.
       Phones write this when they had no fix; a location tool can also
       leave it behind after wiping the position.
    3. An altitude no place on land has (below -450 m, the Dead Sea's
       shore is -430 m; or above 9,000 m, higher than Everest): LOW, the
       GPS block was probably written by hand or by a broken app.

    The privacy warning ("Photo contains its GPS location") stays in the
    metadata tool; this tool does not repeat it.

HOW IT READS THE TAGS:
    Pillow first: it reads tags by number, so it knows every GPS tag, and
    it reads EXIF from JPEG, PNG, WebP and TIFF. exifread is the backup,
    for files Pillow cannot open or where it finds no GPS block. Both fill
    the same plain values, so the checks do not depend on the reader;
    `reader` in the result says which one was used.

WHAT IT DOES NOT DO (later files):
    - Turning the position into an address: location/nominatim.py.
    - Comparing the position with what the photo shows (landmarks).
"""

import io
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import exifread
from PIL import Image
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.location.nominatim import AddressResult

TOOL = "gps"

CLOCK_SLACK_MIN = 10          # GPS and camera clocks this close = "match"
NO_ZONE_SLACK_MIN = 3         # same, when the phone wrote no time zone (see check 1)
ZONE_STEP_MIN = 15            # time zones are whole quarter-hours from UTC
MAX_ZONE_HOURS = 14           # UTC-12 ... UTC+14
LOWEST_LAND_M = -450          # Dead Sea shore, about -430 m
HIGHEST_LAND_M = 9000         # Everest, 8,849 m

# GPS tag numbers (EXIF standard), and two from the EXIF sub-block.
GPS_IFD, EXIF_IFD = 0x8825, 0x8769
TAGS = {
    "lat_ref": 1, "lat": 2, "lon_ref": 3, "lon": 4, "alt_ref": 5, "alt": 6, "time": 7,
    "dir_ref": 16, "dir": 17, "date": 29, "accuracy": 31,
}
DATE_TAKEN, ZONE_TAKEN = 0x9003, 0x9011          # DateTimeOriginal, OffsetTimeOriginal
# exifread's names for the same tags (it has no name for 31 in older versions).
EXIFREAD_NAMES = {
    "lat_ref": "GPS GPSLatitudeRef", "lat": "GPS GPSLatitude", "lon_ref": "GPS GPSLongitudeRef",
    "lon": "GPS GPSLongitude", "alt_ref": "GPS GPSAltitudeRef", "alt": "GPS GPSAltitude",
    "time": "GPS GPSTimeStamp", "dir_ref": "GPS GPSImgDirectionRef", "dir": "GPS GPSImgDirection",
    "date": "GPS GPSDate", "accuracy": ("GPS GPSHPositioningError", "GPS Tag 0x001F"),
    "taken": "EXIF DateTimeOriginal", "zone": "EXIF OffsetTimeOriginal",
}


class GpsResult(BaseModel):
    """What the GPS block says, ready for the map."""

    has_gps_block: bool = False         # any GPS tag at all?
    reader: str | None = None           # "pillow" or "exifread" (the backup)
    latitude: float | None = None       # + north / - south
    longitude: float | None = None      # + east / - west
    altitude_m: float | None = None     # - = below sea level
    direction_deg: float | None = None  # where the camera pointed, 0 = north, 90 = east
    direction_ref: str | None = None    # "true north" or "magnetic north"
    accuracy_m: float | None = None     # horizontal error, metres
    gps_time_utc: str | None = None     # "2026-11-30 13:12:07 UTC"
    camera_time: str | None = None      # "2026-11-30 18:42:07 +05:30"
    # Camera time minus GPS time in minutes, after the camera time is turned
    # into UTC (only when the phone wrote its time zone).
    clock_difference_min: float | None = None
    # Time zone worked out from the two clocks when the phone wrote none,
    # e.g. "+05:30".
    inferred_zone: str | None = None
    clocks_agree: bool | None = None    # None = could not compare
    map_url: str | None = None          # OpenStreetMap page with a pin
    # The address at the position, filled by /api/analyze with
    # location/nominatim.py (None when there is no usable position).
    address: AddressResult | None = None
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Reading: Pillow first, exifread as the backup
# ---------------------------------------------------------------------------
# Both readers return the same plain dict: {"lat": (31, 37, 12.6), "lat_ref":
# "N", "taken": "2026:11:30 18:42:07", ...}, or None when they find no GPS
# block. Everything after reading works on that dict, so it does not matter
# which reader filled it.
def _read_pillow(data: bytes) -> dict[str, Any] | None:
    """Pillow reads tags by NUMBER, so it knows every GPS tag, and reads
    EXIF from JPEG, PNG, WebP and TIFF."""
    with Image.open(io.BytesIO(data)) as img:        # reads the header only, not the pixels
        exif = img.getexif()
        gps = exif.get_ifd(GPS_IFD)
        if not gps:
            return None
        camera = exif.get_ifd(EXIF_IFD)
        values = {key: gps.get(number) for key, number in TAGS.items()}
        values["taken"] = camera.get(DATE_TAKEN)
        values["zone"] = camera.get(ZONE_TAKEN)
    return values


def _read_exifread(data: bytes) -> dict[str, Any] | None:
    """The backup: exifread reads some files Pillow cannot open (e.g. HEIC)."""
    raw = exifread.process_file(io.BytesIO(data), details=False, extract_thumbnail=False)
    if not any(name.startswith("GPS ") for name in raw):
        return None
    values: dict[str, Any] = {}
    for key, names in EXIFREAD_NAMES.items():
        tag = next((raw[n] for n in ((names,) if isinstance(names, str) else names) if n in raw), None)
        if tag is None:
            values[key] = None
        elif isinstance(tag.values, str):
            values[key] = tag.values
        else:                                          # a list of numbers or fractions
            items = list(tag.values)
            values[key] = items[0] if len(items) == 1 else tuple(items)
    return values


def _read(data: bytes) -> tuple[dict[str, Any] | None, str | None]:
    """The GPS values and which reader found them."""
    for name, reader in (("pillow", _read_pillow), ("exifread", _read_exifread)):
        try:
            values = reader(data)
        except Exception:          # broken, hostile or unsupported file: try the next reader
            continue
        if values is not None:
            return values, name
    return None, None


# ---- Turning raw values into numbers and text ----
def _number(value: Any) -> float | None:
    """A number from an int, a fraction (either library's) or one byte;
    None for anything else, and for NaN / infinity / 0-divided fractions."""
    if isinstance(value, (tuple, list)):
        value = value[0] if len(value) == 1 else None
    if isinstance(value, bytes):
        value = value[0] if len(value) == 1 else None
    try:
        number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return number if math.isfinite(number) else None


def _text(value: Any) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("ascii", "replace")
    if not isinstance(value, str):
        return None
    value = value.strip().strip("\x00").strip()
    return value or None


def _three(value: Any) -> tuple[float, float, float] | None:
    """Three numbers: degrees/minutes/seconds or hours/minutes/seconds."""
    if not isinstance(value, (tuple, list)) or len(value) < 3:
        return None
    parts = [_number(v) for v in value[:3]]
    return None if None in parts else (parts[0], parts[1], parts[2])


def _position(v: dict[str, Any]) -> tuple[float, float] | None:
    """Latitude and longitude in decimal degrees, or None when missing,
    out of range, or 0, 0 (phones write that when they had no fix).
    31, 37, 12.6  ->  31 + 37/60 + 12.6/3600 = 31.6202 degrees."""
    lat, lon = _three(v.get("lat")), _three(v.get("lon"))
    if lat is None or lon is None:
        return None
    latitude = lat[0] + lat[1] / 60 + lat[2] / 3600
    longitude = lon[0] + lon[1] / 60 + lon[2] / 3600
    if (_text(v.get("lat_ref")) or "N").upper().startswith("S"):
        latitude = -latitude
    if (_text(v.get("lon_ref")) or "E").upper().startswith("W"):
        longitude = -longitude
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180) or (latitude == 0 and longitude == 0):
        return None
    return round(latitude, 6), round(longitude, 6)


def _gps_time(v: dict[str, Any]) -> datetime | None:
    """GPS date + time of the fix, in UTC. The date is text "2026:11:30",
    the time three fractions (hours, minutes, seconds)."""
    date, clock = _text(v.get("date")), _three(v.get("time"))
    if not date or clock is None:
        return None
    match = re.fullmatch(r"(\d{4})[:-](\d{2})[:-](\d{2})", date)
    hours, minutes, seconds = clock
    if not match or not (0 <= hours < 24 and 0 <= minutes < 60 and 0 <= seconds < 61):
        return None
    try:
        day = datetime(int(match[1]), int(match[2]), int(match[3]), tzinfo=timezone.utc)
    except ValueError:
        return None
    return day + timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _camera_time(v: dict[str, Any]) -> tuple[datetime | None, timedelta | None]:
    """DateTimeOriginal (local time, no zone) and the zone the phone wrote."""
    text = _text(v.get("taken"))
    taken = None
    if text:
        try:
            taken = datetime.strptime(text[:19], "%Y:%m:%d %H:%M:%S")
        except ValueError:
            taken = None
    zone = None
    match = re.fullmatch(r"([+-])(\d{2}):(\d{2})", _text(v.get("zone")) or "")
    if match:
        sign = 1 if match[1] == "+" else -1
        zone = sign * timedelta(hours=int(match[2]), minutes=int(match[3]))
    return taken, zone


def _zone_text(minutes: float) -> str:
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(round(minutes))
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def _spell(minutes: float) -> str:
    """180 -> "3 hours", 1500 -> "1 day 1 hour", 7 -> "7 minutes"."""
    minutes = abs(round(minutes))
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    parts = [f"{n} {word}{'' if n == 1 else 's'}" for n, word in ((days, "day"), (hours, "hour"), (mins, "minute")) if n]
    return " ".join(parts[:2]) or "0 minutes"


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_gps(data: bytes) -> GpsResult:
    """Read the GPS block and check it against the camera clock."""
    result = GpsResult()
    values, reader = _read(data)
    if values is None:
        return result      # no GPS block (or nothing could read the file)
    result.has_gps_block = True
    result.reader = reader

    # ---- What the block holds ----
    position = _position(values)
    if position:
        result.latitude, result.longitude = position
        result.map_url = (
            f"https://www.openstreetmap.org/?mlat={result.latitude}&mlon={result.longitude}"
            f"#map=16/{result.latitude}/{result.longitude}"
        )
    altitude = _number(values.get("alt"))
    if altitude is not None:
        below = _number(values.get("alt_ref")) == 1            # 1 = below sea level
        result.altitude_m = round(-altitude if below else altitude, 1)
    direction = _number(values.get("dir"))
    if direction is not None and 0 <= direction <= 360:
        result.direction_deg = round(direction % 360, 1)
        ref = (_text(values.get("dir_ref")) or "").upper()[:1]
        result.direction_ref = {"T": "true north", "M": "magnetic north"}.get(ref)
    accuracy = _number(values.get("accuracy"))
    if accuracy is not None and accuracy >= 0:
        result.accuracy_m = round(accuracy, 1)

    gps_time = _gps_time(values)
    taken, zone = _camera_time(values)
    if gps_time:
        result.gps_time_utc = gps_time.strftime("%Y-%m-%d %H:%M:%S UTC")
    if taken:
        result.camera_time = taken.strftime("%Y-%m-%d %H:%M:%S") + (f" {_zone_text(zone.total_seconds() / 60)}" if zone is not None else "")

    # ---- Check 2: a GPS block without a usable position ----
    if not position:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="GPS block has no usable position",
            detail=(
                "The photo has a GPS section, but no valid position in it (empty, 0, 0 or out of range). Phones "
                "write this when they had no GPS signal; a tool that wipes the location can also leave it behind."
            ),
        ))

    # ---- Check 1: GPS clock vs camera clock ----
    if gps_time and taken:
        local_minus_utc = (taken.replace(tzinfo=timezone.utc) - gps_time).total_seconds() / 60
        if zone is not None:
            gap = local_minus_utc - zone.total_seconds() / 60          # camera in UTC minus GPS
            result.clock_difference_min = round(gap, 1)
            result.clocks_agree = abs(gap) <= CLOCK_SLACK_MIN
        else:
            # No zone written: the gap must be a whole time zone.
            nearest = round(local_minus_utc / ZONE_STEP_MIN) * ZONE_STEP_MIN
            if abs(nearest) <= MAX_ZONE_HOURS * 60:
                gap = local_minus_utc - nearest
                result.inferred_zone = _zone_text(nearest)
            else:
                gap = local_minus_utc - max(-12 * 60, min(MAX_ZONE_HOURS * 60, nearest))
            result.clock_difference_min = round(gap, 1)
            result.clocks_agree = abs(gap) <= NO_ZONE_SLACK_MIN
            if not result.clocks_agree:
                result.inferred_zone = None
        if not result.clocks_agree:
            far = abs(result.clock_difference_min) > 24 * 60
            result.findings.append(Finding(
                tool=TOOL,
                severity=Severity.MEDIUM if far else Severity.LOW,
                title="GPS time and camera time disagree",
                detail=(
                    f"The GPS says the position was fixed at {result.gps_time_utc}, but the camera says the photo "
                    f"was taken at {result.camera_time}"
                    + (
                        f": {_spell(result.clock_difference_min)} apart. "
                        if zone is not None else
                        f". The phone wrote no time zone, and the gap is {_spell(result.clock_difference_min)} "
                        "off any real time zone. "
                    )
                    + (
                        "That is more than a day, so the location or the date most likely comes from another "
                        "occasion: copied from another photo, or the date was changed."
                        if far else
                        "Phones sometimes reuse an old GPS fix when they have no signal (indoors), but a changed "
                        "date or a location copied from another photo look the same."
                    )
                ),
                evidence={
                    "gps_time_utc": result.gps_time_utc,
                    "camera_time": result.camera_time,
                    "difference_min": result.clock_difference_min,
                },
            ))

    # ---- Check 3: altitude no place on land has ----
    if result.altitude_m is not None and not (LOWEST_LAND_M <= result.altitude_m <= HIGHEST_LAND_M):
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="GPS altitude is not possible on the ground",
            detail=(
                f"The GPS says {result.altitude_m:,.0f} m above sea level. No place on land is "
                f"{'that low' if result.altitude_m < 0 else 'that high'} (the Dead Sea shore is about -430 m, "
                "Everest 8,849 m), so unless it was taken from a plane, the GPS block was probably written by hand "
                "or by a broken app."
            ),
            evidence={"altitude_m": result.altitude_m},
        ))

    return result
