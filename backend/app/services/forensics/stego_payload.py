"""
stego_payload.py  -  steganography engine 5 of 6 (Payload): WHAT the hidden
data is, for every piece the other engines pulled out.

WHAT IT DOES:
    The other engines say WHERE data hides. This one gathers every piece
    they found and looks at its bytes:

        after the end        bytes after the image's end marker that are not
                             known phone data (trailer.py)
        between JPEG blocks  bytes slipped between segments (Structure)
        carved file          a file whose start Structure found (ZIP, EXE ...)
        unknown PNG chunk    a big chunk no standard or app defines
        lowest pixel bits    the bytes the Pixel engine read out

    For each piece (the first MAX_PIECE_BYTES bytes) it reports:
        kind        what it is: a file type (by its signature), "program
                    code" (PHP, JavaScript, shell ... the list in strings.py),
                    "text", "encrypted or compressed data", "padding" or
                    "binary data"
        entropy     bits per byte, 0-8. Text is about 4-5; compressed or
                    encrypted data is close to 8 (every byte value equally
                    likely). Short pieces read a little low, so the
                    "encrypted" line is drawn at 7.5 and needs 256+ bytes.
        printable   the share of readable characters
        preview     the first readable characters, for text and code

    So a trailer of random-looking bytes is named for what it most likely
    is: data encrypted by a hiding tool (steghide, openssl ...), which no
    other check can read.

SEVERITY (no double counting):
    Every other engine already scores where data hides. This one adds a
    scored finding in one case only: PROGRAM CODE in a piece that no other
    tool reads as text (bytes between JPEG blocks, or a file carved out of
    the image data) -> HIGH. strings.py already finds code after the end and
    in metadata; the Pixel engine finds code in the pixel bits. Everything
    else is one INFO finding listing the pieces.

SAFETY:
    Pieces are only read and measured, never unpacked or run.
"""

import io
import math
from collections import Counter

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.payload_scan import _file_kind
from app.services.forensics.stego_pixel import ALPHA_SETS, GREY_SETS, RGB_SETS, StegoPixelResult, read_bits
from app.services.forensics.stego_structure import StegoStructureResult, _is_gzip, _trailer_unknown_ranges
from app.services.forensics.strings import CODE_PATTERNS

TOOL = "stego-payload"

MAX_PIECE_BYTES = 64 * 1024    # bytes of each piece looked at
MAX_PIECES = 12
MIN_PIECE = 16                 # smaller pieces say nothing
ENCRYPTED_ENTROPY = 7.5        # bits per byte
ENCRYPTED_MIN_SIZE = 256       # entropy of shorter pieces reads too low to tell
TEXT_SHARE = 0.85              # printable share for "text"
PREVIEW_CHARS = 80
PRINTABLE = set(range(32, 127)) | {9, 10, 13}

# Pieces strings.py already reads as text, so code there is already scored.
# (Matched anywhere in the source, so "carved file (after the end of the image)" counts too.)
TEXT_READ_ELSEWHERE = {"after the end", "unknown PNG chunk", "lowest pixel bits"}


class PayloadPiece(BaseModel):
    """One piece of hidden data and what it is."""

    source: str                  # "after the end", "between JPEG blocks", "carved file", ...
    offset: int | None = None    # byte position in the file (None for pixel bits)
    size: int                    # bytes of the piece (all of it, not only what was read)
    kind: str                    # "ZIP archive ...", "program code", "text", "encrypted or compressed data", ...
    entropy: float               # bits per byte, 0-8
    printable: float             # share of readable characters, 0-1
    code: str | None = None      # the code pattern found, e.g. "<?php"
    preview: str = ""


class StegoPayloadResult(BaseModel):
    """Every hidden piece the engines found, and what it is."""

    pieces: list[PayloadPiece] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# ------------------------------------------------------------- measuring --
def entropy(data: bytes) -> float:
    """Shannon entropy in bits per byte (0 = one value, 8 = all values equally)."""
    if not data:
        return 0.0
    total = len(data)
    return -sum(n / total * math.log2(n / total) for n in Counter(data).values())


def describe(data: bytes, source: str, offset: int | None, size: int) -> PayloadPiece:
    """What one piece of bytes is."""
    sample = data[:MAX_PIECE_BYTES]
    bits = round(entropy(sample), 3)
    printable = round(sum(b in PRINTABLE for b in sample) / len(sample), 3) if sample else 0.0
    text = sample.decode("latin-1").lower()
    code = next((p for p in CODE_PATTERNS if p in text), None)

    file_kind = _file_kind(sample) or ("gzip archive" if _is_gzip(sample) else None)
    if file_kind:
        kind = file_kind
    elif len(set(sample)) == 1:
        kind = "padding"
    elif code:
        kind = "program code"
    elif printable >= TEXT_SHARE:
        kind = "text"
    elif bits >= ENCRYPTED_ENTROPY and len(sample) >= ENCRYPTED_MIN_SIZE:
        kind = "encrypted or compressed data"
    else:
        kind = "binary data"

    preview = ""
    if kind in ("text", "program code"):
        readable = "".join(chr(b) if b in PRINTABLE else " " for b in sample[:400])
        flat = " ".join(readable.split())
        preview = flat if len(flat) <= PREVIEW_CHARS else flat[: PREVIEW_CHARS - 1] + "…"
    return PayloadPiece(source=source, offset=offset, size=size, kind=kind, entropy=bits,
                        printable=printable, code=code, preview=preview)


# ------------------------------------------------------------- gathering --
def _pixel_bytes(data: bytes, pixel: StegoPixelResult) -> tuple[bytes, str] | None:
    """The bytes of the Pixel engine's strongest hit, read again."""
    if not pixel.hits:
        return None
    hit = max(pixel.hits, key=lambda h: (h.kind not in ("text", "code"), h.length))
    sets = {**RGB_SETS, **ALPHA_SETS, **GREY_SETS}
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            mode = "L" if hit.channels == "grey" else ("RGBA" if "a" in hit.channels else "RGB")
            pixels = np.asarray(img.convert(mode), dtype=np.uint8)
    except Exception:
        return None
    if pixels.ndim == 2:
        pixels = pixels[..., None]
    raw = read_bits(pixels, sets[hit.channels], hit.bits, hit.order, hit.bit_order)[hit.offset:]
    # A message ends where its readable run ends; after it come the photo's
    # own (random-looking) bits, which would make it look encrypted.
    if hit.kind in ("text", "code") and hit.length:
        raw = raw[: hit.length]
    return raw, f"lowest pixel bits ({hit.channels}, {hit.bits} bit{'s' if hit.bits > 1 else ''})"


def gather(data: bytes, structure: StegoStructureResult | None, pixel: StegoPixelResult | None) -> list[PayloadPiece]:
    pieces: list[PayloadPiece] = []

    def add(start: int, end: int, source: str) -> None:
        if end - start >= MIN_PIECE and len(pieces) < MAX_PIECES:
            pieces.append(describe(data[start:min(end, start + MAX_PIECE_BYTES)], source, start, end - start))

    if structure and structure.applicable:
        carved_at = {c.offset for c in structure.carved}
        # Carved files first: each runs to the end of the range it was found in.
        ends = sorted({e for _, e in structure.gap_ranges} | {len(data)})
        for carved in structure.carved:
            end = next((e for e in ends if e > carved.offset), len(data))
            add(carved.offset, end, f"carved file ({carved.where})")
        for start, end in structure.gap_ranges:
            if start not in carved_at:
                add(start, end, "between JPEG blocks")
        if structure.image_end is not None and structure.image_end < len(data):
            for start, end in _trailer_unknown_ranges(data, structure.image_end):
                if start not in carved_at:
                    add(start, end, "after the end")
        for block in structure.blocks:
            if structure.file_type == "PNG" and not block.known and block.size >= 1024:
                add(block.offset + 8, block.offset + block.size - 4, "unknown PNG chunk")

    if pixel and pixel.applicable:
        read = _pixel_bytes(data, pixel)
        if read and len(pieces) < MAX_PIECES:
            raw, source = read
            pieces.append(describe(raw, source, None, len(raw)))
    return pieces


# ------------------------------------------------------------------ main --
def analyze_stego_payload(data: bytes, structure: StegoStructureResult | None,
                          pixel: StegoPixelResult | None) -> StegoPayloadResult:
    """Describe every hidden piece the Structure and Pixel engines found."""
    result = StegoPayloadResult(pieces=gather(data, structure, pixel))
    result.findings = [_finding(result)]
    return result


def _where(piece: PayloadPiece) -> str:
    return piece.source + (f" at byte {piece.offset:,}" if piece.offset is not None else "")


def _finding(result: StegoPayloadResult) -> Finding:
    pieces = result.pieces
    evidence = {"pieces": [p.model_dump() for p in pieces]}
    unread_code = [p for p in pieces if p.code and not any(place in p.source for place in TEXT_READ_ELSEWHERE)]
    if unread_code:
        piece = unread_code[0]
        return Finding(
            tool=TOOL, severity=Severity.HIGH,
            title="Program code is hidden where no viewer looks",
            detail=(f"The data {_where(piece)} contains program code (\"{piece.code}\"): \"{piece.preview}\". It sits "
                    "where image programs skip over it, so it can travel inside a harmless-looking picture and be run "
                    "later by something that knows where to look. Nothing was run."),
            evidence=evidence,
        )
    if not pieces:
        return Finding(
            tool=TOOL, severity=Severity.INFO,
            title="No hidden data to look into",
            detail="The other checks pulled nothing out of this file, so there was nothing to identify.",
        )
    listed = "; ".join(f"{p.kind}, {p.size:,} bytes, {_where(p)} (entropy {p.entropy:.1f})" for p in pieces[:5])
    encrypted = any(p.kind == "encrypted or compressed data" for p in pieces)
    return Finding(
        tool=TOOL, severity=Severity.INFO,
        title=f"What the hidden data is: {pieces[0].kind}"[:120],
        detail=(f"Looked into {len(pieces)} piece(s) the other checks found: {listed}."
                + (" Random-looking bytes (entropy near 8) are what encrypted data looks like, as hiding tools such "
                   "as steghide write it: it cannot be read without the password." if encrypted else "")
                + " The other checks already count these in the score; this only says what they are."),
        evidence=evidence,
    )
