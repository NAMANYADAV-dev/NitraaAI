"""
metadata.py  -  Phase 2 tool: read a photo's EXIF metadata.

WHAT IT DOES:
    Phones and cameras hide extra facts inside every photo, called EXIF
    metadata: who made the camera, which model, when the photo was taken,
    which app last saved it, and often the GPS position.

    `analyze_metadata(data)` reads those facts and returns a MetadataResult:
        - the important facts, ready to show (camera, software, dates, GPS)
        - every readable tag, for the "show all" table
        - a list of Findings: plain-language observations, for example
              "Edited with Adobe Photoshop"        (medium)
              "Photo contains its GPS location"    (low, privacy)
              "No camera metadata found"           (low)

WHY IT MATTERS FOR FORENSICS:
    - Editing apps often write their name into the "Software" tag.
    - A "modified" date later than the "taken" date means it was re-saved.
    - Missing metadata can mean it was stripped on purpose (or by a social
      media site, which also strips it, so it is a hint, not proof).
    - The camera model and GPS feed Phase 5 (location) and Phase 6 (device).

SAFETY:
    Metadata is written by whoever made the file, so it is UNTRUSTED text.
    Every value is cleaned (control characters removed, length capped)
    before we store or show it. A broken or hostile EXIF block must never
    crash the analysis: any reader error just means "no metadata".
"""

import io
import re
from typing import Any

import exifread
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "metadata"

# Longest text we keep from one tag, and the most tags we keep in total.
# Stops a file from stuffing megabytes of junk text into our response.
MAX_VALUE_LENGTH = 300
MAX_TAGS = 400

# Names that show the photo went through an editing app. Matched inside the
# "Software" tag, ignoring upper/lower case. A match is a HINT of editing
# (the app may only have resized or exported it), so it is "medium", not "high".
EDITING_SOFTWARE = (
    "photoshop",
    "lightroom",
    "gimp",
    "snapseed",
    "picsart",
    "canva",
    "affinity",
    "paint.net",
    "pixelmator",
    "facetune",
    "meitu",
    "photoscape",
    "photopea",
    "luminar",
    "capture one",
)


# ---------------------------------------------------------------------------
# The result this tool returns
# ---------------------------------------------------------------------------
class GpsPosition(BaseModel):
    """A position in decimal degrees (what maps use).
    latitude: + is north, - is south. longitude: + is east, - is west."""

    latitude: float
    longitude: float


class MetadataResult(BaseModel):
    """Everything the metadata tool found in one image."""

    has_exif: bool = False                 # was there any EXIF at all?
    camera_make: str | None = None         # e.g. "OPPO", "Apple", "Canon"
    camera_model: str | None = None        # e.g. "CPH2387", "iPhone 15"
    software: str | None = None            # last app that saved it
    taken_at: str | None = None            # "2026-11-30 18:42:07" (camera clock)
    modified_at: str | None = None         # last time it was saved
    gps: GpsPosition | None = None
    # Every readable tag, e.g. {"Image Make": "OPPO", "EXIF ISOSpeedRatings": "100"}
    tags: dict[str, str] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _clean(value: Any) -> str:
    """Turn any tag value into short, safe text: no control characters
    (they can break logs or hide content), no padding, at most 300 chars."""
    text = _CONTROL_CHARS.sub(" ", str(value)).strip()
    if len(text) > MAX_VALUE_LENGTH:
        text = text[:MAX_VALUE_LENGTH] + "..."
    return text


def _exif_date(value: str | None) -> str | None:
    """EXIF writes dates as "2026:11:30 18:42:07". Show them as
    "2026-11-30 18:42:07", which everyone reads correctly."""
    if not value:
        return None
    match = re.match(r"^(\d{4}):(\d{2}):(\d{2})(.*)$", value)
    return f"{match[1]}-{match[2]}-{match[3]}{match[4]}" if match else value


def _to_degrees(tag: Any) -> float | None:
    """GPS is stored as three fractions: degrees, minutes, seconds,
    e.g. 31, 37, 12.6  ->  31 + 37/60 + 12.6/3600 = 31.6202 degrees."""
    try:
        d, m, s = (float(part) for part in tag.values[:3])
    except (AttributeError, ValueError, TypeError, ZeroDivisionError):
        return None
    return d + m / 60 + s / 3600


def _read_gps(raw: dict[str, Any]) -> GpsPosition | None:
    """Build a GPS position from the four GPS tags, or None if any is
    missing or out of range (a hostile file could write nonsense)."""
    lat = _to_degrees(raw.get("GPS GPSLatitude"))
    lon = _to_degrees(raw.get("GPS GPSLongitude"))
    if lat is None or lon is None:
        return None
    # "S" (south) and "W" (west) make the number negative.
    if str(raw.get("GPS GPSLatitudeRef", "N")).strip().upper().startswith("S"):
        lat = -lat
    if str(raw.get("GPS GPSLongitudeRef", "E")).strip().upper().startswith("W"):
        lon = -lon
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    # 0, 0 is in the ocean: phones write it when they had no GPS fix.
    if lat == 0 and lon == 0:
        return None
    return GpsPosition(latitude=round(lat, 6), longitude=round(lon, 6))


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_metadata(data: bytes) -> MetadataResult:
    """Read the EXIF metadata of an image (already checked by the security
    gate) and turn it into facts + findings."""

    # 1. Read the raw tags. details=False skips the huge, mostly unreadable
    #    maker notes; extract_thumbnail=False skips the embedded preview image
    #    (Phase 3 compares that thumbnail separately).
    try:
        raw: dict[str, Any] = exifread.process_file(
            io.BytesIO(data), details=False, extract_thumbnail=False
        )
    except Exception:
        # A broken or hostile EXIF block: treat it as "no metadata".
        raw = {}

    result = MetadataResult()

    # 2. Keep every readable tag as clean text (for the "show all" table).
    for name, value in list(raw.items())[:MAX_TAGS]:
        result.tags[_clean(name)] = _clean(value)

    # 3. No EXIF at all.
    if not result.tags:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="No camera metadata found",
            detail=(
                "This image carries no EXIF data, so we cannot see which device took it or when. "
                "Social media apps and messengers remove it automatically, but it can also be "
                "removed on purpose to hide where a photo came from."
            ),
        ))
        return result

    result.has_exif = True

    # 4. The key facts. EXIF keeps them under fixed tag names.
    result.camera_make = result.tags.get("Image Make") or None
    result.camera_model = result.tags.get("Image Model") or None
    result.software = result.tags.get("Image Software") or None
    result.taken_at = _exif_date(result.tags.get("EXIF DateTimeOriginal"))
    result.modified_at = _exif_date(result.tags.get("Image DateTime"))
    result.gps = _read_gps(raw)

    # 5. Findings, one per observation.

    # Camera: which device made it.
    if result.camera_make or result.camera_model:
        # Many models already start with the brand ("Canon EOS R5"); avoid "Canon Canon".
        make, model = result.camera_make or "", result.camera_model or ""
        device = model if make and model.lower().startswith(make.lower()) else f"{make} {model}".strip()
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title=f"Taken with {device}",
            detail="The camera or phone wrote its make and model into the photo.",
            evidence={"make": result.camera_make, "model": result.camera_model},
        ))
    else:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Camera make and model are missing",
            detail=(
                "The image has some metadata but no camera details. Photos straight from a phone "
                "or camera almost always have them, so they may have been removed."
            ),
        ))

    # Software: was it saved by an editing app?
    if result.software:
        editor = next((name for name in EDITING_SOFTWARE if name in result.software.lower()), None)
        if editor:
            result.findings.append(Finding(
                tool=TOOL,
                severity=Severity.MEDIUM,
                title=f"Saved by editing software: {result.software}",
                detail=(
                    "The last program that saved this image is a photo editor. That does not prove "
                    "the content was changed (it may only have been resized or exported), but the "
                    "image is not straight from the camera."
                ),
                evidence={"software": result.software},
            ))
        else:
            result.findings.append(Finding(
                tool=TOOL,
                severity=Severity.INFO,
                title=f"Saved by {result.software}",
                detail="Usually the camera's own firmware or the phone's system version.",
                evidence={"software": result.software},
            ))

    # Dates: was it saved again after it was taken?
    if result.taken_at:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title=f"Taken on {result.taken_at}",
            detail="From the camera's own clock, which can be wrong or set by hand.",
            evidence={"taken_at": result.taken_at},
        ))
    if result.taken_at and result.modified_at and result.taken_at != result.modified_at:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Saved again after it was taken",
            detail=(
                f"Taken {result.taken_at}, last saved {result.modified_at}. Something rewrote the "
                "file after the photo was taken, such as an edit, a rotation or an export."
            ),
            evidence={"taken_at": result.taken_at, "modified_at": result.modified_at},
        ))

    # GPS: a privacy risk, and a lead for location checks (Phase 5).
    if result.gps:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Photo contains its GPS location",
            detail=(
                f"Taken at {result.gps.latitude}, {result.gps.longitude}. Anyone who gets this file "
                "can see where it was taken. Remove the location before sharing photos publicly."
            ),
            evidence=result.gps.model_dump(),
        ))

    return result
