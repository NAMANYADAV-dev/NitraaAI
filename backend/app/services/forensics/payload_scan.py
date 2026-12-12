"""
payload_scan.py  -  Phase 4: files and encoded payloads hidden in metadata.

WHAT IT DOES:
    `scan_payloads(data, regions)` looks inside the image's METADATA blocks
    (EXIF, XMP, comments, PNG text chunks ...; strings.py finds them) for
    two things plain-text checks miss:

    1. WHOLE FILES hidden inside a block (a "polyglot": the file is both an
       image and, say, a ZIP). Found by their signatures:
           ZIP / Office / JAR  PK 03 04          RAR      Rar! 1A 07
           7-Zip               7z BC AF 27 1C    PDF      %PDF-1.
           Windows program     MZ + "This program cannot be run in DOS mode"
           Linux program       7F E L F          macOS program  CF FA ED FE
           Java class / Mach-O CA FE BA BE       HTML page      <!DOCTYPE html / <html
    2. BASE64 blocks: long runs of A-Z a-z 0-9 + / that decode to one of the
       files above, or to text that looks like code. (Base64 turns any file
       into letters, so a script stored this way slips past text checks.)
       Decoded pictures are NORMAL: XMP keeps thumbnails and Google's depth
       maps as base64 JPEG/PNG. Unknown binary is ignored (apps store that).

    Data AFTER the end of the image is trailer.py's job, not this file's.

SAFETY:
    Nothing found is ever run, opened or unpacked. At most MAX_DECODE bytes
    of each base64 block are decoded, at most MAX_BLOCKS blocks are looked
    at, and at most MAX_HITS hits are kept.
"""

import base64
import binascii
import re

from pydantic import BaseModel

MAX_DECODE = 64 * 1024      # bytes of each base64 block that are decoded
MAX_BLOCKS = 50             # base64 blocks looked at per file
MAX_HITS = 10
MIN_BASE64 = 200            # characters: shorter runs are ordinary text or IDs

# (signature, what it is, extra check). The extra check gets the bytes from
# the signature on and must be True for a hit (avoids chance matches).
_DOS = b"This program cannot be run in DOS mode"
FILE_SIGNATURES: list[tuple[bytes, str, object]] = [
    # ZIP: "version needed" below 64 and a file name under 512 bytes.
    (b"PK\x03\x04", "ZIP archive (or Office / JAR file)",
     lambda b: len(b) >= 30 and b[4] < 64 and int.from_bytes(b[26:28], "little") < 512),
    (b"Rar!\x1a\x07", "RAR archive", None),
    (b"7z\xbc\xaf\x27\x1c", "7-Zip archive", None),
    (b"%PDF-1.", "PDF document", None),
    (b"MZ", "Windows program (EXE/DLL)", lambda b: _DOS in b[:512]),
    (b"\x7fELF", "Linux program (ELF)", lambda b: len(b) >= 16 and b[4] in (1, 2) and b[5] in (1, 2)),
    # Mach-O 64-bit: CPU type x86-64 or ARM64 (byte 7 is 0x01).
    (b"\xcf\xfa\xed\xfe", "macOS program (Mach-O)", lambda b: len(b) >= 8 and b[7] == 1 and b[4] in (7, 12)),
    # Java class (major version 45-80) or a macOS "fat" program (few parts).
    (b"\xca\xfe\xba\xbe", "Java class or macOS program",
     lambda b: len(b) >= 8 and (45 <= int.from_bytes(b[6:8], "big") <= 80 or 0 < int.from_bytes(b[4:8], "big") < 20)),
    (b"<!DOCTYPE html", "HTML page", None),
    (b"<html", "HTML page", None),
]
# Decoded base64 that is one of these is a normal embedded picture.
PICTURE_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF8", b"RIFF")

_BASE64_RUN = re.compile(rb"(?:[A-Za-z0-9+/]|&#x[aAdD];|\r|\n){%d,}={0,2}" % MIN_BASE64)
_WRAPPING = re.compile(rb"&#x[aAdD];|\s")


class HiddenPayload(BaseModel):
    """One file or encoded payload found inside a metadata block."""

    kind: str          # "ZIP archive (or Office / JAR file)", "script", ...
    how: str           # "file inside metadata" or "base64 inside metadata"
    offset: int        # where it starts in the file (bytes)
    size: int          # bytes of the block (base64: of the decoded data)
    preview: str = ""  # first readable characters, for scripts


def _file_kind(chunk: bytes) -> str | None:
    """The file type whose signature starts `chunk`, else None."""
    for signature, kind, check in FILE_SIGNATURES:
        if chunk.startswith(signature) and (check is None or check(chunk)):
            return kind
    return None


def _script_text(decoded: bytes, patterns: tuple[str, ...]) -> str | None:
    """Readable decoded text containing a code pattern: its first 80 characters."""
    sample = decoded[:4096]
    printable = sum(32 <= b < 127 or b in (9, 10, 13) for b in sample)
    if not sample or printable / len(sample) < 0.9:
        return None
    text = sample.decode("ascii", errors="ignore")
    if any(p in text.lower() for p in patterns):
        return " ".join(text.split())[:80]
    return None


def scan_payloads(data: bytes, regions: list[tuple[int, int]], code_patterns: tuple[str, ...]) -> list[HiddenPayload]:
    """Look for hidden files and encoded payloads in the given byte ranges."""
    hits: list[HiddenPayload] = []

    # 1. Files sitting inside a block.
    for start, end in regions:
        kinds_here: set[str] = set()
        for signature, kind, check in FILE_SIGNATURES:
            if kind in kinds_here:            # "<!DOCTYPE html" and "<html": one HTML page
                continue
            pos = data.find(signature, start, end)
            while pos != -1 and len(hits) < MAX_HITS:
                chunk = data[pos:end]
                if check is None or check(chunk):
                    hits.append(HiddenPayload(kind=kind, how="file inside metadata", offset=pos, size=end - pos))
                    kinds_here.add(kind)
                    break        # one hit per type per block is enough
                pos = data.find(signature, pos + 1, end)

    # 2. Base64 blocks.
    blocks = 0
    for start, end in regions:
        for match in _BASE64_RUN.finditer(data, start, end):
            if blocks >= MAX_BLOCKS or len(hits) >= MAX_HITS:
                return hits
            blocks += 1
            text = _WRAPPING.sub(b"", match.group())
            text = text[: -(-MAX_DECODE // 3) * 4]                  # whole 4-character groups
            if len(text) < MIN_BASE64:
                continue
            try:
                decoded = base64.b64decode(text + b"=" * (-len(text) % 4), validate=True)[:MAX_DECODE]
            except (binascii.Error, ValueError):
                continue
            if decoded.startswith(PICTURE_SIGNATURES):
                continue                                              # thumbnail / depth map
            kind = _file_kind(decoded)
            if kind:
                hits.append(HiddenPayload(kind=kind, how="base64 inside metadata",
                                          offset=match.start(), size=len(decoded)))
                continue
            script = _script_text(decoded, code_patterns)
            if script:
                hits.append(HiddenPayload(kind="script or commands", how="base64 inside metadata",
                                          offset=match.start(), size=len(decoded), preview=script))
    return hits
