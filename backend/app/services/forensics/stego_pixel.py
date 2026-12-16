"""
stego_pixel.py  -  steganography engine 1 of 6 (Pixel): READ what is hidden
in the lowest pixel bits.

WHAT IT DOES:
    stego.py MEASURES whether the lowest bits look written (chi-square, RS).
    This engine tries to READ them, the way the zsteg tool does, in our own
    NumPy (zsteg itself is never run on uploads):

        bits        bit 0 only ("b1"), or bits 1 and 0 ("b2")
        channels    rgb, bgr, r, g, b  (+ rgba, a when there is alpha;
                    grey for black-and-white images)
        order       row by row (left to right, top to bottom), or column
                    by column
        bit order   first bit = the byte's highest bit (MSB) or lowest (LSB)

    That is 40 ways for a colour picture, 56 with alpha, 8 for grey. For each way it reads the first READ_BYTES bytes
    and keeps the result only when it clearly MEANS something:
        - it starts with a known file signature (ZIP, RAR, 7z, PDF, EXE,
          ELF, Mach-O, Java, HTML: the list in payload_scan.py, plus
          pictures and gzip), at the very start or after a 4-byte length;
        - or it is readable text: a long run of letters with real variety
          (not "UUUU", which a smooth gradient can give by itself).
    Text with program code in it (the list in strings.py) counts as code.

    SHADOWS: a message hidden in 2 bits, read back with only 1 of them,
    gives half of every letter's bits, and that can look like letters too
    ("BDdDDFt..."). It is only half as long, though: the real way reads the
    whole message. So when several ways give text, the LONGEST readable run
    is reported. Every hit stays in the evidence.

WHY BOTH ENGINES:
    The measuring tests can say "something is there" without saying what;
    this engine says WHAT when a simple tool hid it in reading order. A
    tool that scatters bits at random (with a password) cannot be read
    this way: then only the measuring tests (stego.py) can see it.

SEVERITY:
    a hidden file or program code   HIGH   (a hiding tool: verdict malicious)
    a hidden text message           MEDIUM (verdict suspicious)
    nothing readable                INFO   (says how many ways were tried)

WHEN IT DOES NOT RUN:
    The same files as stego.py: JPEG (saving throws the lowest bits away),
    palette or 16-bit images, other non-lossless formats.

SAFETY:
    Only the first few kilobytes of each way are built, so a huge image
    costs no more than a small one. Nothing read out is ever run or
    unpacked: it is only compared with signatures and shown as text.
"""

import io
import math

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.payload_scan import PICTURE_SIGNATURES, _file_kind
from app.services.forensics.stego import LOSSLESS
from app.services.forensics.strings import CODE_PATTERNS

TOOL = "stego-pixel"

READ_BYTES = 4096        # bytes read out per way (enough for any header and a text sample)
LENGTH_PREFIX = 4        # many tools write the message length first (4 bytes)
MIN_TEXT = 20            # characters in a row before it counts as text
MIN_DISTINCT = 8         # different characters needed (a gradient gives "UUUU...")
MIN_LETTER_SHARE = 0.6   # letters and spaces among those characters
MAX_SAME_SHARE = 0.4     # one character may be at most this share of the run
PREVIEW_CHARS = 80
MAX_HITS = 10

# Extra signatures beyond payload_scan.FILE_SIGNATURES.
EXTRA_SIGNATURES: list[tuple[bytes, str]] = [
    (b"\x1f\x8b\x08", "gzip archive"),
    *((sig, "picture (JPEG / PNG / GIF / WebP)") for sig in PICTURE_SIGNATURES),
]
PRINTABLE = set(range(32, 127)) | {9, 10, 13}

# Channel sets, by image mode.
RGB_SETS = {"rgb": (0, 1, 2), "bgr": (2, 1, 0), "r": (0,), "g": (1,), "b": (2,)}
ALPHA_SETS = {"rgba": (0, 1, 2, 3), "a": (3,)}
GREY_SETS = {"grey": (0,)}


class PixelHit(BaseModel):
    """One way of reading the lowest bits that gave a file or text."""

    channels: str        # "rgb", "bgr", "r", ..., "grey"
    bits: int            # 1 = bit 0 only, 2 = bits 1 and 0
    order: str           # "rows" or "columns"
    bit_order: str       # "msb" (highest bit first) or "lsb"
    kind: str            # "ZIP archive ...", "text", "code"
    offset: int          # 0, or 4 when a 4-byte length came first
    preview: str = ""    # first readable characters (text and code)
    length: int = 0      # characters of readable text in a row (0 for files)


class StegoPixelResult(BaseModel):
    """What the Pixel engine read out of the lowest bits."""

    applicable: bool = False
    reason: str | None = None       # why it did not run
    ways_tried: int = 0
    hits: list[PixelHit] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------- reading --
def read_bits(pixels: np.ndarray, channels: tuple[int, ...], bits: int, order: str, bit_order: str,
              n_bytes: int = READ_BYTES) -> bytes:
    """The first `n_bytes` bytes hidden in the lowest `bits` bits, one way.

    `pixels`: height x width x channels, uint8.
    """
    h, w, c = pixels.shape
    values_needed = math.ceil(n_bytes * 8 / bits)
    pixels_needed = math.ceil(values_needed / len(channels))
    if order == "columns":
        cols = min(w, math.ceil(pixels_needed / h))
        flat = pixels[:, :cols].transpose(1, 0, 2).reshape(-1, c)
    else:
        rows = min(h, math.ceil(pixels_needed / w))
        flat = pixels[:rows].reshape(-1, c)
    values = flat[:pixels_needed][:, list(channels)].reshape(-1)[:values_needed]

    # Each value gives `bits` bits, its higher one first (bit 1, then bit 0).
    stream = np.stack([(values >> shift) & 1 for shift in range(bits - 1, -1, -1)], axis=1).reshape(-1)
    stream = stream[: len(stream) // 8 * 8].astype(np.uint8)
    return np.packbits(stream, bitorder="big" if bit_order == "msb" else "little").tobytes()


def _signature(chunk: bytes) -> str | None:
    kind = _file_kind(chunk)
    if kind:
        return kind
    for signature, name in EXTRA_SIGNATURES:
        if chunk.startswith(signature):
            return name
    return None


def readable_text(chunk: bytes) -> str | None:
    """The text a chunk starts with, if it is clearly meant to be read."""
    run = 0
    for byte in chunk:
        if byte not in PRINTABLE:
            break
        run += 1
    if run < MIN_TEXT:
        return None
    text = chunk[:run].decode("ascii")
    letters = sum(ch.isalpha() or ch == " " for ch in text)
    most_common = max(text.count(ch) for ch in set(text))
    if len(set(text)) < MIN_DISTINCT or letters / run < MIN_LETTER_SHARE or most_common / run > MAX_SAME_SHARE:
        return None
    return text


def _meaning(data: bytes) -> tuple[str, int, str, int] | None:
    """(kind, offset, preview, text length) when the bytes start with a file or text."""
    for offset in (0, LENGTH_PREFIX):
        chunk = data[offset:]
        kind = _signature(chunk)
        if kind:
            return kind, offset, "", 0
        text = readable_text(chunk)
        if text:
            flat = " ".join(text.split())
            preview = flat if len(flat) <= PREVIEW_CHARS else flat[: PREVIEW_CHARS - 1] + "…"
            is_code = any(pattern in text.lower() for pattern in CODE_PATTERNS)
            return ("code" if is_code else "text"), offset, preview, len(text)
    return None


# ------------------------------------------------------------------- main --
def analyze_stego_pixel(data: bytes) -> StegoPixelResult:
    """Try to read a file or message out of the lowest pixel bits."""
    result = StegoPixelResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format or ""
            mode = img.mode
            img = ImageOps.exif_transpose(img)
            if mode in ("L", "LA"):
                pixels = np.asarray(img.convert("L"), dtype=np.uint8)[..., None]
                sets = GREY_SETS
            elif mode in ("RGBA", "PA") or "transparency" in img.info:
                pixels = np.asarray(img.convert("RGBA"), dtype=np.uint8)
                sets = {**RGB_SETS, **ALPHA_SETS}
            else:
                pixels = np.asarray(img.convert("RGB"), dtype=np.uint8)
                sets = RGB_SETS
    except Exception:
        return result

    if fmt in ("JPEG", "MPO"):
        result.reason = "JPEG saving throws the lowest bits away, so nothing hidden in them can be read."
    elif mode in ("P", "PA", "1", "I;16", "I"):
        result.reason = "This image stores palette numbers or 16-bit values, so its lowest bits cannot be read as hidden data."
    elif fmt not in LOSSLESS:
        result.reason = f"Hidden bits can only be read from lossless files (PNG, BMP, TIFF, WebP); this is {fmt or 'unknown'}."
    if result.reason:
        return result  # stego.py already explains this to the user; no second finding

    result.applicable = True
    seen: set[tuple[str, str]] = set()
    for bits in (1, 2):
        for name, channels in sets.items():
            for order in ("rows", "columns"):
                for bit_order in ("msb", "lsb"):
                    result.ways_tried += 1
                    meaning = _meaning(read_bits(pixels, channels, bits, order, bit_order))
                    if not meaning or len(result.hits) >= MAX_HITS:
                        continue
                    kind, offset, preview, length = meaning
                    if (kind, preview) in seen:   # the same thing read another way
                        continue
                    seen.add((kind, preview))
                    result.hits.append(PixelHit(channels=name, bits=bits, order=order, bit_order=bit_order,
                                                kind=kind, offset=offset, preview=preview, length=length))

    result.findings = _findings(result)
    return result


def _how(hit: PixelHit) -> str:
    """'bit 0 of red, green and blue, row by row, highest bit first'."""
    names = {"r": "red", "g": "green", "b": "blue", "a": "alpha", "grey": "grey"}
    colours = [names[ch] for ch in hit.channels] if hit.channels != "grey" else ["grey"]
    listed = colours[0] if len(colours) == 1 else ", ".join(colours[:-1]) + " and " + colours[-1]
    which = "bit 0" if hit.bits == 1 else "bits 1 and 0"
    order = "row by row" if hit.order == "rows" else "column by column"
    first = "highest bit first" if hit.bit_order == "msb" else "lowest bit first"
    after = ", after a 4-byte length" if hit.offset else ""
    return f"{which} of {listed}, {order}, {first}{after}"


def _findings(result: StegoPixelResult) -> list[Finding]:
    files = [h for h in result.hits if h.kind not in ("text", "code")]
    # Longest readable run first: the real way, not a shadow (see SHADOWS).
    code = sorted((h for h in result.hits if h.kind == "code"), key=lambda h: -h.length)
    text = sorted((h for h in result.hits if h.kind == "text"), key=lambda h: -h.length)
    evidence = {"hits": [h.model_dump() for h in result.hits]}

    if files:
        hit = files[0]
        return [Finding(
            tool=TOOL, severity=Severity.HIGH,
            title=f"A {hit.kind} is hidden in the lowest pixel bits"[:120],
            detail=(f"Read from {_how(hit)}. The start of the hidden bits is a real file header, which does not "
                    "happen by chance. Someone used a hiding tool to put a file inside the picture. It was not "
                    "unpacked or opened."),
            evidence=evidence,
        )]
    if code:
        hit = code[0]
        return [Finding(
            tool=TOOL, severity=Severity.HIGH,
            title="Program code is hidden in the lowest pixel bits",
            detail=(f"Read from {_how(hit)}: \"{hit.preview}\". Code hidden in the pixels can be pulled out and "
                    "run later by a program that knows where to look. Do not open this file with anything but an "
                    "image viewer."),
            evidence=evidence,
        )]
    if text:
        hit = text[0]
        return [Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title="A hidden text message is in the lowest pixel bits",
            detail=(f"Read from {_how(hit)}: \"{hit.preview}\". Readable text does not appear in the lowest bits "
                    "of a normal picture: someone hid a message there."),
            evidence=evidence,
        )]
    return [Finding(
        tool=TOOL, severity=Severity.INFO,
        title="No file or message could be read from the lowest bits",
        detail=(f"Tried {result.ways_tried} ways of reading them (as the zsteg tool does). Data hidden at random "
                "places with a password cannot be read this way; the hidden-bit tests measure that instead."),
    )]
