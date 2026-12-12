"""
strings.py  -  Phase 2 tool: readable text hidden inside the file's bytes.

WHAT IT DOES:
    `analyze_strings(data, mime_type)` looks through the raw bytes of the file
    for runs of readable text (like the classic `strings` command) and
    returns a StringsResult with:
        - the text found, where it was found, and its position in the file
        - web addresses and email addresses pulled out of that text
        - anything that looks like program code or shell commands
        - Findings for what matters

WHERE IT LOOKS (the important trick):
    The picture itself is stored as compressed data that looks random. Random
    bytes form short "words" by pure chance, so scanning the whole file would
    give hundreds of junk results. So we SKIP the picture data and read only
    the parts where real text lives:
        JPEG: only the text-holding blocks (EXIF, XMP, comments, ICC colour
              profile, ...), skipping the compressed image data and the
              binary number tables, plus anything AFTER the "end of image"
              marker
        PNG:  every chunk except the image data (IDAT), plus anything after
              the final IEND chunk
        other formats: the whole file, with a stricter "looks like words" filter

WHY IT MATTERS:
    - Editing apps and AI tools often leave their names in XMP text blocks.
    - Attackers hide scripts in images ("PHP web shell in a JPEG comment") so
      a file upload filter that only checks the extension lets them in.
    - Text AFTER the end of the image is never shown by viewers, so it is a
      classic hiding place. (Phase 4 adds a full check for hidden files.)
      But many phones store normal data there too (a motion-photo video,
      an HDR gain map, Samsung's camera block). trailer.py recognises those,
      so only data that fits nothing known raises the alarm.

SAFETY:
    All text is untrusted: it is cleaned, capped in length and count, and
    only ever shown as plain text. We NEVER run or follow anything we find.
"""

import re
import struct

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.payload_scan import HiddenPayload, scan_payloads
from app.services.forensics.trailer import TrailerResult, read_trailer

TOOL = "strings"

MIN_LENGTH = 6          # shortest run of readable characters we keep
MAX_STRINGS = 300       # most strings we return
MAX_STRING_LENGTH = 200 # longest single string we return
STRICT_MIN_LENGTH = 10  # for "other formats" where we scan the whole file

# Printable ASCII (space to ~) plus tab: what a "readable run" is made of.
_READABLE_RUN = re.compile(rb"[\x20-\x7e\t]{%d,}" % MIN_LENGTH)

_URL = re.compile(r"https?://[^\s\"'<>]{4,}", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+")

# Web addresses that are normal inside photos: they only name the metadata
# FORMATS (Adobe XMP, W3C RDF, Dublin Core, IPTC, ...), they are not links.
KNOWN_FORMAT_ADDRESSES = (
    "ns.adobe.com",
    "www.w3.org",
    "purl.org",
    "iptc.org",
    "cipa.jp",
    "ns.google.com",
    "ns.useplus.org",
    "www.npes.org",
    "www.color.org",
    "www.apple.com/DTDs",
)

# Text that looks like program code or commands. Finding any of these inside
# an IMAGE is a strong red flag (web shells, droppers, XSS payloads).
CODE_PATTERNS = (
    "<?php", "<script", "eval(", "base64_decode", "shell_exec", "passthru(",
    "system(", "exec(", "powershell", "cmd.exe", "/bin/sh", "/bin/bash",
    "document.cookie", "javascript:", "onerror=", "fromcharcode",
    "subprocess", "import os", "wget http", "curl http",
    # Added with the payload scan: more PHP, browser and Windows tricks.
    "<?=", "assert(", "preg_replace(", "<iframe", "onload=", "invoke-expression",
    "frombase64string", "certutil -decode", "nc -e ", "/dev/tcp/",
)


class FoundString(BaseModel):
    """One run of readable text."""

    text: str
    offset: int   # position in the file, in bytes from the start
    region: str   # "metadata" (a text block), "after-end" (after the image), "file"


class StringsResult(BaseModel):
    """What the strings tool found."""

    total_found: int = 0                 # before the MAX_STRINGS cap
    strings: list[FoundString] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)       # unusual web addresses only
    emails: list[str] = Field(default_factory=list)
    code_like: list[FoundString] = Field(default_factory=list)
    # Files or base64-encoded payloads inside the metadata (payload_scan.py).
    hidden_payloads: list[HiddenPayload] = Field(default_factory=list)
    bytes_after_end: int = 0             # size of data after the image's end marker
    # What those bytes are (embedded JPEG, motion video, Samsung block ...).
    # None when there is nothing after the end.
    trailer: TrailerResult | None = None
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Finding the parts of the file that can hold real text
# ---------------------------------------------------------------------------
def _jpeg_text_regions(data: bytes) -> tuple[list[tuple[int, int]], int | None]:
    """Walk the JPEG's blocks ("segments"). Return the (start, end) ranges of
    every segment EXCEPT the compressed image data, and the position where
    the image ends (None if no proper end was found)."""
    regions: list[tuple[int, int]] = []
    pos = 2  # skip the FF D8 "start of image" marker
    size = len(data)
    while pos + 4 <= size:
        if data[pos] != 0xFF:
            return regions, None  # not a marker where one should be: stop safely
        marker = data[pos + 1]
        if marker == 0xD9:  # FF D9 = end of image
            return regions, pos + 2
        if marker == 0xFF or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            pos += 1 if marker == 0xFF else 2  # padding / markers with no length
            continue
        length = struct.unpack(">H", data[pos + 2 : pos + 4])[0]  # includes its own 2 bytes
        segment_end = min(size, pos + 2 + length)
        if marker == 0xDA:  # FF DA = start of scan: compressed image data follows
            # Skip to the next real marker: FF followed by anything but 00
            # (a stuffed byte) or D0-D7 (restart markers inside the data).
            scan = segment_end
            while scan + 1 < size:
                if data[scan] == 0xFF and data[scan + 1] != 0x00 and not 0xD0 <= data[scan + 1] <= 0xD7:
                    break
                scan += 1
            pos = scan
            continue
        # Keep only blocks that hold TEXT-like data: APP0-APP15 (EXIF, XMP,
        # ICC profile, maker data...) and COM (comments). Skip the number
        # tables (quantization DB, Huffman C4, frame header C0-CF...): they are
        # binary and would only produce junk like "(7),01444".
        if 0xE0 <= marker <= 0xEF or marker == 0xFE:
            regions.append((pos + 4, segment_end))  # the segment's content
        pos = segment_end
    return regions, None


def _png_text_regions(data: bytes) -> tuple[list[tuple[int, int]], int | None]:
    """Walk the PNG's chunks. Return the content of every chunk EXCEPT the
    image data (IDAT), and the position right after the final IEND chunk."""
    regions: list[tuple[int, int]] = []
    pos = 8  # skip the 8-byte PNG signature
    size = len(data)
    while pos + 12 <= size:
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        kind = data[pos + 4 : pos + 8]
        content_start, content_end = pos + 8, min(size, pos + 8 + length)
        if kind != b"IDAT":
            regions.append((content_start, content_end))
        pos = content_end + 4  # skip the 4-byte checksum
        if kind == b"IEND":
            return regions, pos
    return regions, None


def _looks_like_words(text: str) -> bool:
    """Strict filter for whole-file scans: mostly letters, digits and spaces,
    with at least 4 letters. Rejects random-looking runs like '#5$a%!kq'."""
    letters = sum(ch.isalpha() for ch in text)
    plain = sum(ch.isalnum() or ch in " .,:;-_/()'" for ch in text)
    return letters >= 4 and plain / len(text) >= 0.85


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_strings(data: bytes, mime_type: str) -> StringsResult:
    """Find readable text in an image already checked by the security gate."""
    result = StringsResult()

    try:
        if mime_type == "image/jpeg":
            regions, image_end = _jpeg_text_regions(data)
        elif mime_type == "image/png":
            regions, image_end = _png_text_regions(data)
        else:
            regions, image_end = [(0, len(data))], None
    except (struct.error, IndexError):
        regions, image_end = [(0, len(data))], None  # odd structure: scan everything
    structured = mime_type in ("image/jpeg", "image/png") and regions != [(0, len(data))]

    # Whole files or base64 payloads hidden INSIDE the metadata blocks.
    if structured:
        result.hidden_payloads = scan_payloads(data, list(regions), CODE_PATTERNS)

    # Data after the image's end marker: never shown by image viewers.
    if image_end is not None and image_end < len(data):
        result.bytes_after_end = len(data) - image_end
        regions.append((image_end, len(data)))
        result.trailer = read_trailer(data[image_end:])

    found: list[FoundString] = []
    for start, end in regions:
        region = "after-end" if image_end is not None and start >= image_end else (
            "metadata" if structured else "file"
        )
        for match in _READABLE_RUN.finditer(data, start, end):
            text = match.group().decode("ascii").strip()
            if len(text) < MIN_LENGTH:
                continue
            if region == "file" and (len(text) < STRICT_MIN_LENGTH or not _looks_like_words(text)):
                continue
            found.append(FoundString(
                text=text[:MAX_STRING_LENGTH] + ("..." if len(text) > MAX_STRING_LENGTH else ""),
                offset=match.start(),
                region=region,
            ))

    result.total_found = len(found)
    result.strings = found[:MAX_STRINGS]

    # Pull out addresses and code-like text (from ALL found strings, not
    # only the first 300 we return, so nothing important is missed).
    urls: set[str] = set()
    emails: set[str] = set()
    for item in found:
        lower = item.text.lower()
        for url in _URL.findall(item.text):
            if not any(known in url.lower() for known in KNOWN_FORMAT_ADDRESSES):
                urls.add(url[:MAX_STRING_LENGTH])
        emails.update(e[:MAX_STRING_LENGTH] for e in _EMAIL.findall(item.text))
        if any(pattern in lower for pattern in CODE_PATTERNS):
            result.code_like.append(item)
    result.urls = sorted(urls)[:50]
    result.emails = sorted(emails)[:50]
    result.code_like = result.code_like[:20]

    # ---- Findings ----
    if result.code_like:
        sample = result.code_like[0]
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.HIGH,
            title="Code or commands hidden inside the image",
            detail=(
                f"Found {len(result.code_like)} piece(s) of text that look like program code or shell "
                "commands, for example: \"" + sample.text[:80] + "\". Attackers hide scripts in images "
                "to sneak them past upload filters. Do not open this file with anything but an image viewer."
            ),
            evidence={"examples": [s.model_dump() for s in result.code_like[:5]]},
        ))

    if result.hidden_payloads:
        first = result.hidden_payloads[0]
        kinds = ", ".join(dict.fromkeys(p.kind for p in result.hidden_payloads))
        encoded = first.how.startswith("base64")
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.HIGH,
            title=(f"Encoded {first.kind} hidden in the metadata" if encoded
                   else f"A {first.kind} is hidden in the metadata")[:120],
            detail=(
                f"Inside the image's metadata blocks we found: {kinds}. "
                + ("It was stored as base64 (letters and digits), which hides it from simple text checks. "
                   if encoded else
                   "A file inside an image can pass upload filters as a picture and be unpacked or run later. ")
                + (f"It starts: \"{first.preview}\". " if first.preview else "")
                + "Nothing was opened or run. Do not open this file with anything but an image viewer."
            ),
            evidence={"payloads": [p.model_dump() for p in result.hidden_payloads[:5]]},
        ))

    trailer = result.trailer
    code_after_end = any(s.region == "after-end" for s in result.code_like)
    if result.bytes_after_end and trailer and trailer.recognised and not code_after_end:
        # Every byte is known phone data: tell the user what it is, no alarm.
        kinds = ", ".join(dict.fromkeys(p.label for p in trailer.pieces))
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Normal phone data after the end of the image",
            detail=(
                f"The {result.bytes_after_end:,} bytes after the image are data phones store there: {kinds}. "
                "This is expected for modern phone photos."
                + (f" It points to: {trailer.device_hint}." if trailer.device_hint else "")
            ),
            evidence={
                "bytes_after_end": result.bytes_after_end,
                "pieces": [p.model_dump() for p in trailer.pieces],
            },
        ))
    elif result.bytes_after_end:
        after_text = [s for s in found if s.region == "after-end"]
        known = trailer.pieces if trailer else []
        # Bytes that fit no known piece. If all of it looked like phone data
        # but code was found in it, count all of it: the "phone data" is suspect.
        unknown = trailer.unknown_bytes if trailer and trailer.unknown_bytes else result.bytes_after_end
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.MEDIUM,
            title=f"{unknown:,} bytes hidden after the end of the image",
            detail=(
                "Image viewers stop reading at the image's end marker, so anything after it is never "
                "shown. That space is a classic place to hide text, files or code."
                + (f" Part of it is normal phone data ({', '.join(dict.fromkeys(p.label for p in known))}), "
                   f"but {unknown:,} bytes fit nothing a phone writes." if known and unknown < result.bytes_after_end else "")
                + (f" It contains readable text such as \"{after_text[0].text[:60]}\"." if after_text else "")
            ),
            evidence={
                "bytes_after_end": result.bytes_after_end,
                "unknown_bytes": unknown,
                "pieces": [p.model_dump() for p in known],
            },
        ))

    if result.urls or result.emails:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Web or email addresses found in the file",
            detail="These may point to the author, the app that made the image, or where it came from.",
            evidence={"urls": result.urls[:10], "emails": result.emails[:10]},
        ))

    return result
