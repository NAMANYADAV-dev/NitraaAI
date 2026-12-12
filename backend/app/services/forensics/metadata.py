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
    - Times are shown with their time zone (OffsetTime tags, e.g. +05:30)
      when the phone wrote one: "18:42" means little without knowing where.
    - XMP (from xmp.py) is the second metadata block: editors write their
      whole save history there, Photoshop lists pasted-in files, and AI
      tools write an "AI-made" label. Read even when there is no EXIF.
    - The "File" group (from file_structure.py) says how the picture itself
      is stored. A progressive JPEG or a header size that differs from the
      EXIF size hints that something other than the camera saved the file.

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

from app.core.heif import heif_exif
from app.schemas.finding import Finding, Severity
from app.services.forensics.composite import compute_composite
from app.services.forensics.composite import fmt_dms as _dms
from app.services.forensics.composite import fmt_exposure as _exposure
from app.services.forensics.composite import fmt_num as _num
from app.services.forensics.file_structure import FileStructureResult, analyze_file_structure
from app.services.forensics.maker_notes import MakerNotesResult, analyze_maker_notes
from app.services.forensics.iptc_icc import IccResult, IptcResult, analyze_icc, analyze_iptc
from app.services.forensics.jpeg_comment import JpegCommentResult, analyze_jpeg_comments
from app.services.forensics.xmp import XmpResult, analyze_xmp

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
    # How the picture itself is stored (exiftool's "File" group): read from
    # the image header, so it is filled even when there is no EXIF.
    file: FileStructureResult = Field(default_factory=FileStructureResult)
    # Values worked out from several tags (exiftool's "Composite" group),
    # e.g. {"Megapixels": "12.0", "Light Value": "8.2"}. See composite.py.
    composite: dict[str, str] = Field(default_factory=dict)
    # The camera maker's private block: signature, decoded values, findings.
    maker_notes: MakerNotesResult = Field(default_factory=MakerNotesResult)
    # The XMP block: edit history, pasted-in files, AI label, document IDs.
    xmp: XmpResult = Field(default_factory=XmpResult)
    iptc: IptcResult = Field(default_factory=IptcResult)   # captions, credits (iptc_icc.py)
    icc: IccResult = Field(default_factory=IccResult)      # colour profile (iptc_icc.py)
    comment: JpegCommentResult = Field(default_factory=JpegCommentResult)  # COM text (jpeg_comment.py)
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


def _exif_date(value: str | None, offset: str | None = None) -> str | None:
    """EXIF writes dates as "2026:11:30 18:42:07". Show them as
    "2026-11-30 18:42:07", which everyone reads correctly, and add the time
    zone when the phone wrote one: "2026-11-30 18:42:07 +05:30"."""
    if not value:
        return None
    match = re.match(r"^(\d{4}):(\d{2}):(\d{2})(.*)$", value)
    text = f"{match[1]}-{match[2]}-{match[3]}{match[4]}" if match else value
    # Only a real offset like "+05:30" or "-08:00" is added (untrusted text).
    if offset and re.fullmatch(r"[+-]\d{2}:\d{2}", offset):
        text = f"{text} {offset}"
    return text


# ---------------------------------------------------------------------------
# Readable values (like exiftool shows them)
# ---------------------------------------------------------------------------
# EXIF stores many numbers as fractions: FNumber 17/10, FocalLength 279/50.
# exifread prints them like that. These helpers turn them into what a person
# (and exiftool) would write: f/1.7, 5.6 mm, 1/100 s.
#  The number helpers (_num, _exposure, _dms) live in composite.py, which
#  uses them too.
RATIONAL_TYPES = (5, 10)  # EXIF field types: unsigned / signed fraction


def _readable(name: str, tag: Any) -> str:
    """The value of one tag as readable text. Falls back to exifread's own
    text for anything that is not a fraction we know how to show."""
    printable = str(tag)
    if getattr(tag, "field_type", None) not in RATIONAL_TYPES:
        return printable
    try:
        numbers = [float(v) for v in tag.values]
    except (TypeError, ValueError, ZeroDivisionError):
        return printable
    if not numbers:
        return printable
    field = name.split(" ", 1)[-1]  # "EXIF FNumber" -> "FNumber"
    first = numbers[0]

    if field in ("GPSLatitude", "GPSLongitude", "GPSDestLatitude", "GPSDestLongitude") and len(numbers) == 3:
        return _dms(numbers)
    if field == "GPSTimeStamp" and len(numbers) == 3:
        h, m, s = numbers
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d}"
    if len(numbers) > 1:  # any other list of fractions: decimals, comma-separated
        return ", ".join(_num(n, 3) for n in numbers)

    if field == "ExposureTime":
        return _exposure(first)
    if field == "ShutterSpeedValue":  # APEX: time = 1 / 2^value
        return _exposure(1 / 2 ** first) if abs(first) < 64 else printable
    if field in ("ApertureValue", "MaxApertureValue"):  # APEX: f-number = 2^(value/2)
        return _num(2 ** (first / 2)) if abs(first) < 64 else printable
    if field == "FNumber":
        return _num(first)
    if field == "FocalLength":
        return f"{_num(first)} mm"
    if field == "ExposureBiasValue":
        return "0" if first == 0 else f"{first:+.1f}"
    if field == "GPSAltitude":
        return f"{_num(first)} m"
    if field == "SubjectDistance":
        return f"{_num(first, 2)} m"
    return _num(first, 3)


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


def _is_maker_note(name: str) -> bool:
    """The raw maker-note block or a value decoded from it."""
    return name == "EXIF MakerNote" or name.startswith("MakerNote ")


def _sniff_mime(data: bytes) -> str | None:
    """Tell JPEG from PNG by the first bytes (the "magic number"), so this
    tool does not need the upload's mime type passed in."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def _as_int(text: str | None) -> int | None:
    """EXIF sizes arrive as text like "4000"; anything else -> None."""
    try:
        return int(text) if text else None
    except ValueError:
        return None


def _file_findings(result: MetadataResult) -> list[Finding]:
    """Findings from the File group, compared with what EXIF claims."""
    findings: list[Finding] = []
    file = result.file

    # Progressive JPEG while EXIF names a camera: phones and cameras save
    # "Baseline" JPEGs, editors and websites often save "Progressive" ones.
    if file.progressive and (result.camera_make or result.camera_model):
        findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Saved as a progressive JPEG",
            detail=(
                "Phones and cameras almost always save baseline JPEGs. A progressive JPEG "
                "usually means an editor, a website or an app saved the file again after the "
                "camera did. It is a hint of re-saving, not proof of editing."
            ),
            evidence={"encoding_process": file.encoding_process},
        ))

    # Header size vs EXIF size. Some phones write the two numbers swapped
    # when the photo is rotated, so a swap alone is not counted.
    exif_w = _as_int(result.tags.get("EXIF ExifImageWidth"))
    exif_h = _as_int(result.tags.get("EXIF ExifImageLength"))
    if file.image_width and file.image_height and exif_w and exif_h:
        header = (file.image_width, file.image_height)
        if header not in ((exif_w, exif_h), (exif_h, exif_w)):
            findings.append(Finding(
                tool=TOOL,
                severity=Severity.MEDIUM,
                title="Image size differs from the size in EXIF",
                detail=(
                    f"The picture is {header[0]} x {header[1]} pixels, but its EXIF says "
                    f"{exif_w} x {exif_h}. The image was resized or cropped after the camera "
                    "wrote its metadata, and the old metadata was kept."
                ),
                evidence={"header": f"{header[0]}x{header[1]}", "exif": f"{exif_w}x{exif_h}"},
            ))

    return findings


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_metadata(data: bytes) -> MetadataResult:
    """Read the EXIF metadata of an image (already checked by the security
    gate) and turn it into facts + findings."""

    # 1. Read the raw tags. details=True also reads the maker notes (see
    #    maker_notes.py); extract_thumbnail=False skips the embedded preview
    #    image (Phase 3 compares that thumbnail separately).
    #    A maker note is the part most likely to be broken, so if reading it
    #    fails we read again without it rather than lose ALL the metadata.
    #    HEIC: exifread's own HEIC reader misses some files' EXIF, so it is
    #    given the EXIF block itself (plain TIFF bytes, see core/heif.py).
    source = heif_exif(data) or data
    raw: dict[str, Any] = {}
    for details in (True, False):
        try:
            raw = exifread.process_file(io.BytesIO(source), details=details, extract_thumbnail=False)
            break
        except Exception:
            raw = {}  # a broken or hostile EXIF block: try the simpler read, then give up

    result = MetadataResult()

    # 1a. XMP: its own block, so it is read whether or not there is EXIF.
    result.xmp = analyze_xmp(data)

    # 1a+. IPTC and the ICC colour profile: their own blocks too.
    result.iptc = analyze_iptc(data)
    result.icc = analyze_icc(data)
    result.comment = analyze_jpeg_comments(data)

    # 1b. The File group, from the image header (works without EXIF too).
    mime = _sniff_mime(data)
    if mime:
        result.file = analyze_file_structure(data, mime)

    # 2. Keep every readable tag as clean, readable text (for the "show all"
    #    table): fractions become 1.7, 5.6 mm, 1/100 and so on. The maker
    #    note is left out here: its raw bytes are a long unreadable list, and
    #    its decoded values have their own group (2c).
    standard = [(n, v) for n, v in raw.items() if not _is_maker_note(str(n))]
    for name, value in standard[:MAX_TAGS]:
        result.tags[_clean(name)] = _clean(_readable(str(name), value))

    # 2c. Maker notes: the camera maker's private block (see maker_notes.py).
    result.maker_notes = analyze_maker_notes(raw, result.tags.get("Image Make"))

    # 2b. Composite values (image size, light value, full dates ...). Image
    #     size comes from the header, so this can fill even without EXIF.
    result.composite = {name: _clean(value) for name, value in compute_composite(raw, result.file).items()}

    # 3. No EXIF at all (XMP may still have something to say).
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
        result.findings.extend(result.xmp.findings)
        result.findings.extend(_iptc_icc_findings(result))
        return result

    result.has_exif = True

    # 4. The key facts. EXIF keeps them under fixed tag names.
    result.camera_make = result.tags.get("Image Make") or None
    result.camera_model = result.tags.get("Image Model") or None
    result.software = result.tags.get("Image Software") or None
    # Each date has its own time-zone tag: OffsetTimeOriginal for "taken",
    # OffsetTime for "last saved" (EXIF 2.31+, written by most new phones).
    taken_raw = result.tags.get("EXIF DateTimeOriginal")
    modified_raw = result.tags.get("Image DateTime")
    result.taken_at = _exif_date(taken_raw, result.tags.get("EXIF OffsetTimeOriginal"))
    result.modified_at = _exif_date(modified_raw, result.tags.get("EXIF OffsetTime"))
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
    # Compare the bare clock times: a time zone written on only one of the
    # two dates must not look like a re-save.
    if taken_raw and modified_raw and taken_raw != modified_raw:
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

    # File group checks (progressive JPEG, header size vs EXIF size).
    result.findings.extend(_file_findings(result))

    # Maker notes: wrong brand (edited metadata), missing (re-saved), or present.
    result.findings.extend(result.maker_notes.findings)

    # XMP: edit history, pasted-in files, AI label ...
    result.findings.extend(_xmp_findings(result))

    # IPTC and colour profile (an editor already named above is not repeated).
    result.findings.extend(_iptc_icc_findings(result))

    return result


# Findings (EXIF / XMP) that already name an editing app.
EDITOR_TITLES = ("Saved by editing software", "XMP says it was made with", "Made with an AI image tool",
                 "Edit history found", "Photoshop edit history found")


def _iptc_icc_findings(result: MetadataResult) -> list[Finding]:
    """IPTC, ICC and JPEG comment findings. Their "made with <editor>" (LOW) is dropped
    when EXIF or XMP already named an editor, so one app is not counted
    two or three times; the INFO ones are always kept."""
    named = any(f.title.startswith(EDITOR_TITLES) for f in result.findings)
    return [
        f for f in result.iptc.findings + result.icc.findings + result.comment.findings
        if not (named and f.severity == Severity.LOW)
    ]


def _xmp_findings(result: MetadataResult) -> list[Finding]:
    """The XMP findings, without saying the same thing twice: when EXIF
    already reported an editor in "Software", XMP's "made with <editor>"
    adds nothing (its edit history, AI label etc. are always kept)."""
    exif_editor = any(f.title.startswith("Saved by editing software") for f in result.findings)
    return [
        f for f in result.xmp.findings
        if not (exif_editor and f.title.startswith("XMP says it was made with"))
    ]
