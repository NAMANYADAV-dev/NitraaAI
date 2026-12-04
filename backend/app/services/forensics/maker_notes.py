"""
maker_notes.py  -  Metadata upgrade: the camera maker's private block.

WHAT IT DOES:
    Inside EXIF there is one tag, "MakerNote", where each camera maker
    stores its own private data in its own format: lens serial number,
    focus points, shutter count, picture style, face detection ...

    `analyze_maker_notes(raw, camera_make)` does two things with it:

    1. Reads the SIGNATURE at the start of the block. Most makers start it
       with their name, e.g.
            "Nikon\\0\\2"      -> Nikon        "Apple iOS\\0" -> Apple
            "FUJIFILM"        -> Fujifilm     "SONY DSC "   -> Sony
            "OLYMPUS\\0"       -> Olympus      "HUAWEI\\0\\0"  -> Huawei
       Canon, Samsung, Xiaomi and many phones use no signature (just a
       plain list of tags), so for them we can only say "no signature".
    2. Collects the tags exifread could decode (it knows Apple, Canon,
       Casio, DJI, Fujifilm, Nikon, Olympus and Sony) as readable text.

WHY IT MATTERS FOR FORENSICS:
    - The maker note is hard to fake well: changing the "Make" tag is one
      click in any EXIF editor, but rebuilding a maker's private block is
      not. So a Nikon maker note in a photo whose Make says "Canon" is
      strong evidence the metadata was edited (MEDIUM).
    - Photo editors and websites often drop or break the maker note. A
      photo that claims to come straight from a big camera brand (which
      always writes one) but has none was probably re-saved (LOW hint).
    - Phase 6 (device check) can use serial numbers and shutter counts
      from here.

SAFETY:
    The block is untrusted binary. We only compare its first bytes with
    known signatures; decoding is left to exifread (inside metadata.py's
    try/except). Every value is cleaned and capped like other tags.
"""

import re
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "metadata"

MAX_VALUE_LENGTH = 300
MAX_TAGS = 200
HEADER_BYTES = 32  # only the start of the block is needed for the signature

# Signature at the start of the block -> the maker it belongs to.
# Longest first, so "LEICA CAMERA AG" wins over "LEICA".
SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"LEICA CAMERA AG\x00", "Leica"),
    (b"SONY MOBILE", "Sony"),
    (b"Panasonic\x00", "Panasonic"),
    (b"Apple iOS\x00", "Apple"),
    (b"OM SYSTEM\x00", "Olympus"),
    (b"OLYMPUS\x00", "Olympus"),
    (b"SONY DSC ", "Sony"),
    (b"SONY CAM ", "Sony"),
    (b"SONY PI\x00", "Sony"),
    (b"HUAWEI\x00", "Huawei"),
    (b"PENTAX \x00", "Pentax"),
    (b"FUJIFILM", "Fujifilm"),
    (b"SIGMA\x00", "Sigma"),
    (b"FOVEON\x00", "Sigma"),
    (b"Nikon\x00", "Nikon"),
    (b"OLYMP\x00", "Olympus"),
    (b"LEICA\x00", "Leica"),
    (b"RICOH\x00", "Ricoh"),
    (b"Ricoh", "Ricoh"),
    (b"AOC\x00", "Pentax"),
    (b"QVC\x00", "Casio"),
    (b"KDK", "Kodak"),
)

# Which "Make" values fit each maker. Some makers share formats: Leica
# cameras built with Panasonic write Panasonic notes; Pentax belongs to
# Ricoh; Honor phones came from Huawei.
MAKES_FOR: dict[str, tuple[str, ...]] = {
    "Nikon": ("nikon",),
    "Olympus": ("olympus", "om digital", "om system"),
    "Fujifilm": ("fuji",),
    "Apple": ("apple",),
    "Sony": ("sony",),
    "Panasonic": ("panasonic", "leica"),
    "Leica": ("leica",),
    "Pentax": ("pentax", "ricoh", "asahi"),
    "Ricoh": ("ricoh", "pentax"),
    "Casio": ("casio",),
    "Sigma": ("sigma",),
    "Huawei": ("huawei", "honor"),
    "Kodak": ("kodak",),
}

# Brands whose cameras always write a maker note. Missing one is a hint the
# file was re-saved by something else. (Phones like OPPO or Xiaomi do not
# always write one, so they are not listed.)
ALWAYS_WRITE = ("canon", "nikon", "sony", "fujifilm", "olympus", "om digital", "panasonic", "pentax", "apple")

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class MakerNotesResult(BaseModel):
    """What the maker note block holds."""

    present: bool = False
    size: int = 0                        # bytes in the block
    signature_maker: str | None = None   # maker named by the signature, e.g. "Nikon"
    # Tags exifread could decode, e.g. {"ShutterCount": "12345"}
    tags: dict[str, str] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)


def _clean(value: Any) -> str:
    text = _CONTROL_CHARS.sub(" ", str(value)).strip()
    return text[:MAX_VALUE_LENGTH] + ("..." if len(text) > MAX_VALUE_LENGTH else "")


def _block_start(tag: Any) -> tuple[bytes, int]:
    """exifread gives the block as a list of byte values. Return its first
    HEADER_BYTES as bytes, and the full size."""
    values = getattr(tag, "values", None)
    if isinstance(values, (bytes, bytearray)):
        return bytes(values[:HEADER_BYTES]), len(values)
    if isinstance(values, list):
        head = bytes(v & 0xFF for v in values[:HEADER_BYTES] if isinstance(v, int))
        return head, len(values)
    return b"", 0


def signature_maker(head: bytes) -> str | None:
    """The maker named by the block's first bytes, or None (no signature)."""
    return next((maker for sig, maker in SIGNATURES if head.startswith(sig)), None)


def _make_fits(maker: str, camera_make: str) -> bool:
    make = camera_make.lower()
    return any(name in make for name in MAKES_FOR.get(maker, (maker.lower(),)))


def analyze_maker_notes(raw: dict[str, Any], camera_make: str | None) -> MakerNotesResult:
    """Read the maker note from exifread's raw tags (read with details=True)."""
    result = MakerNotesResult()

    # Decoded tags: exifread names them "MakerNote <Name>". Unnamed ones
    # ("Tag 0x0043") and empty values are noise: a parser guessing at a
    # format it does not really know.
    for name, value in raw.items():
        if not str(name).startswith("MakerNote ") or len(result.tags) >= MAX_TAGS:
            continue
        short, text = str(name)[len("MakerNote "):], _clean(value)
        if short.startswith("Tag 0x") or text in ("", "[]"):
            continue
        result.tags[_clean(short)] = text

    block = raw.get("EXIF MakerNote")
    if block is not None:
        head, result.size = _block_start(block)
        result.present = result.size > 0
        result.signature_maker = signature_maker(head)
    elif result.tags:
        result.present = True

    make = (camera_make or "").strip()

    # ---- Findings ----
    if result.present and result.signature_maker and make and not _make_fits(result.signature_maker, make):
        # exifread picks its decoder by the Make tag, so here it used the
        # wrong one: whatever it "decoded" is junk. Keep none of it.
        result.tags = {}
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.MEDIUM,
            title=f"Maker notes are from {result.signature_maker}, but the camera says {make}",
            detail=(
                f"The camera maker's private data block is written in {result.signature_maker}'s format, "
                f"while the Make tag says \"{make}\". Changing the Make tag is easy; rebuilding a maker's "
                "private block is not, so the metadata was probably edited or copied from another photo."
            ),
            evidence={"signature_maker": result.signature_maker, "make": make},
        ))
    elif result.present:
        who = result.signature_maker or "the camera maker"
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title=f"Maker notes from {who} found",
            detail=(
                f"The photo keeps the camera maker's private data ({result.size:,} bytes"
                + (f", {len(result.tags)} values decoded" if result.tags else "")
                + "). Editors and websites often remove it, so its presence fits a file close to the camera."
            ),
            evidence={"size": result.size, "signature_maker": result.signature_maker, "decoded": len(result.tags)},
        ))
    elif make and any(brand in make.lower() for brand in ALWAYS_WRITE):
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Maker notes are missing",
            detail=(
                f"{make} cameras always store a private data block in their photos, but this file has none. "
                "It was probably re-saved by an editor, an app or a website that dropped it."
            ),
            evidence={"make": make},
        ))

    return result
