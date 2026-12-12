"""
jpeg_comment.py  -  Metadata upgrade: the JPEG comment (COM block).

WHAT IT DOES:
    `analyze_jpeg_comments(data)` reads the JPEG's COM blocks: free text some
    programs write when they save a JPEG. Several leave a fixed signature:

        "CREATOR: gd-jpeg v1.0 (using IJG JPEG v62), quality = 75"
                                  PHP's GD library: resized by a website
        "Created with GIMP"       GIMP's default comment
        "Optimized by JPEGmini"   an optimiser re-saved it
        "LEAD Technologies ..."   the LEADTOOLS library
        "... ImageMagick ..."     ImageMagick (servers, scripts)
        "AppleMark"               old Apple software

    Every comment is shown as text. A known program gives a finding:
        INFO  "Re-saved by <program>"            (libraries, optimisers)
        LOW   "JPEG comment says it was made with <editor>"   (editing apps;
              dropped by metadata.py when EXIF/XMP/IPTC already named one)
    Code hidden in comments is strings.py's job, not this file's.

SAFETY:
    Walks only the segment headers before the image data (start of scan),
    checks every length, keeps at most MAX_COMMENTS comments of MAX_VALUE
    characters each.
"""

import re
import struct

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.xmp import EDITORS

MAX_COMMENTS = 10
MAX_VALUE = 300

# (pattern, program name, kind). kind "editor" = an editing app (LOW),
# "resaver" = a library or optimiser that re-saved the file (INFO).
SIGNATURES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"CREATOR: gd-jpeg", re.I), "PHP GD (a website's image library)", "resaver"),
    (re.compile(r"Optimi[sz]ed by JPEGmini", re.I), "JPEGmini (an image optimiser)", "resaver"),
    (re.compile(r"LEAD Technologies", re.I), "LEADTOOLS (an image library)", "resaver"),
    (re.compile(r"ImageMagick", re.I), "ImageMagick (an image library)", "resaver"),
    (re.compile(r"^AppleMark", re.I), "AppleMark (old Apple software)", "resaver"),
]
_QUALITY = re.compile(r"quality\s*=\s*(\d{1,3})", re.I)


class JpegCommentResult(BaseModel):
    """The JPEG's comments and the program they name, if any."""

    comments: list[str] = Field(default_factory=list)
    program: str | None = None       # "PHP GD (a website's image library)", "Gimp"
    quality: int | None = None       # gd-jpeg writes "quality = 75"
    findings: list[Finding] = Field(default_factory=list)


def _comments(data: bytes) -> list[str]:
    """Text of every COM segment before the image data."""
    if data[:2] != b"\xff\xd8":
        return []
    out: list[str] = []
    pos = 2
    while pos + 4 <= len(data) and len(out) < MAX_COMMENTS:
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker == 0xFF:               # fill byte
            pos += 1
            continue
        if marker in (0xD9, 0xDA):       # end of image / start of scan: stop
            break
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:   # markers without a length
            pos += 2
            continue
        (length,) = struct.unpack(">H", data[pos + 2:pos + 4])
        if length < 2 or pos + 2 + length > len(data):
            break
        if marker == 0xFE:
            raw = data[pos + 4:pos + 2 + length]
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("latin-1")
            text = " ".join("".join(ch if ch.isprintable() else " " for ch in text).split())
            if text:
                out.append(text[:MAX_VALUE])
        pos += 2 + length
    return out


def analyze_jpeg_comments(data: bytes) -> JpegCommentResult:
    """Read the comments and name the program. Never raises."""
    result = JpegCommentResult()
    try:
        result.comments = _comments(data)
    except Exception:
        return result
    if not result.comments:
        return result

    kind = None
    for text in result.comments:
        for pattern, name, what in SIGNATURES:
            if pattern.search(text):
                result.program, kind = name, what
                break
        else:
            editor = next((n for n in EDITORS if n in text.lower()), None)
            if editor:
                result.program, kind = editor.title(), "editor"
        if result.program:
            quality = _QUALITY.search(text)
            if quality and 1 <= int(quality.group(1)) <= 100:
                result.quality = int(quality.group(1))
            break

    shown = "; ".join(f"\"{c[:80]}\"" for c in result.comments[:3])
    if kind == "resaver":
        at = f" at quality {result.quality}" if result.quality else ""
        result.findings.append(Finding(
            tool="metadata",
            severity=Severity.INFO,
            title=f"Re-saved by {result.program}{at}"[:120],
            detail=(
                f"The JPEG comment {shown} is the signature of {result.program}. The picture was saved again by "
                "it, usually when a website or tool resized or compressed it, so camera traces are weaker."
            ),
            evidence={"comment": result.comments[0], "program": result.program, "quality": result.quality},
        ))
    elif kind == "editor":
        result.findings.append(Finding(
            tool="metadata",
            severity=Severity.LOW,
            title=f"JPEG comment says it was made with {result.program}"[:120],
            detail=(
                f"The JPEG comment {shown} names {result.program}, an editing app, so the picture was saved there. "
                "That does not show what was changed."
            ),
            evidence={"comment": result.comments[0], "program": result.program},
        ))
    else:
        result.findings.append(Finding(
            tool="metadata",
            severity=Severity.INFO,
            title=f"JPEG comment: {result.comments[0][:80]}"[:120],
            detail=(
                f"The file carries a JPEG comment: {shown}. Programs and people can write anything here; "
                "it names no known program."
            ),
            evidence={"comments": result.comments},
        ))
    return result
