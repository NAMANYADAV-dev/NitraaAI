"""
test_maker_notes.py  -  tests for the maker-note reader (maker_notes.py)
and how the metadata tool uses it.

WHAT IT CHECKS:
    1. The signature at the start of the block names the right maker
       (Nikon, Apple, Sony, Fujifilm, Huawei, Leica ...), and a block with
       no signature (Canon, Samsung, phones) names none.
    2. Findings:
         - maker note fits the Make tag          -> INFO "Maker notes from X found"
         - maker note from a different brand     -> MEDIUM (metadata edited)
         - big camera brand with no maker note   -> LOW "Maker notes are missing"
         - phone brand with no maker note        -> nothing
         - brands that share formats (Leica with Panasonic notes) -> no alarm
    3. Decoded values are kept when the brand fits, and thrown away when it
       does not (exifread decoded them with the wrong maker's rules).
    4. The metadata tool keeps the raw block out of the "all tags" table,
       returns `maker_notes`, and still reads the other tags.

    Every test photo is built in memory with Pillow.
    Run with:   uv run pytest
"""

import io
import struct

from PIL import Image

from app.schemas.finding import Severity
from app.services.forensics.maker_notes import signature_maker
from app.services.forensics.metadata import analyze_metadata

MAKE, EXIF_IFD, MAKER_NOTE = 0x010F, 0x8769, 0x927C

# A tiny but real Nikon maker note: "Nikon\0" + version + its own TIFF block
# with one tag (0x0002 ISOSetting = 0, 200).
_TIFF = (
    b"MM\x00\x2a\x00\x00\x00\x08"
    + struct.pack(">H", 1)
    + struct.pack(">HHIHH", 0x0002, 3, 2, 0, 200)
    + b"\x00\x00\x00\x00"
)
NIKON_NOTE = b"Nikon\x00\x02\x10\x00\x00" + _TIFF
APPLE_NOTE = b"Apple iOS\x00\x00\x01MM" + b"\x00" * 30
PANASONIC_NOTE = b"Panasonic\x00\x00\x00" + b"\x00" * 20
NO_SIGNATURE_NOTE = struct.pack("<H", 1) + struct.pack("<HHII", 0x0001, 3, 1, 5) + b"\x00" * 4


def photo(make: str | None, note: bytes | None) -> bytes:
    exif = Image.Exif()
    if make:
        exif[MAKE] = make
    exif.get_ifd(EXIF_IFD)[0x9003] = "2026:11:30 18:42:07"  # DateTimeOriginal
    if note is not None:
        exif.get_ifd(EXIF_IFD)[MAKER_NOTE] = note
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24)).save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def maker_findings(result) -> dict[str, Severity]:
    return {f.title: f.severity for f in result.findings if "aker notes" in f.title}


# ------------------------------------------------------------ signatures --
def test_signatures_name_the_maker():
    cases = {
        b"Nikon\x00\x02\x10\x00\x00": "Nikon",
        b"Apple iOS\x00\x00\x01": "Apple",
        b"SONY DSC \x00\x00\x00": "Sony",
        b"FUJIFILM\x0c\x00\x00\x00": "Fujifilm",
        b"OLYMPUS\x00II": "Olympus",
        b"OM SYSTEM\x00\x00\x00": "Olympus",
        b"HUAWEI\x00\x00": "Huawei",
        b"LEICA CAMERA AG\x00": "Leica",
        b"Panasonic\x00\x00\x00": "Panasonic",
        b"AOC\x00MM": "Pentax",
        b"QVC\x00\x00\x00": "Casio",
    }
    for head, maker in cases.items():
        assert signature_maker(head) == maker, head


def test_no_signature():
    assert signature_maker(NO_SIGNATURE_NOTE) is None
    assert signature_maker(b"") is None
    assert signature_maker(b"\xff\x00garbage") is None


# -------------------------------------------------------------- findings --
def test_matching_maker_note_is_info_and_decoded():
    result = analyze_metadata(photo("NIKON CORPORATION", NIKON_NOTE))
    notes = result.maker_notes
    assert notes.present and notes.signature_maker == "Nikon"
    assert notes.size == len(NIKON_NOTE)
    assert notes.tags == {"ISOSetting": "[0, 200]"}
    assert maker_findings(result) == {"Maker notes from Nikon found": Severity.INFO}


def test_wrong_brand_is_flagged_and_its_values_dropped():
    result = analyze_metadata(photo("Canon", NIKON_NOTE))
    assert maker_findings(result) == {
        "Maker notes are from Nikon, but the camera says Canon": Severity.MEDIUM
    }
    # exifread decoded the Nikon block with Canon's rules: junk, so none is kept.
    assert result.maker_notes.tags == {}


def test_apple_note_in_a_phone_claiming_another_brand():
    result = analyze_metadata(photo("OPPO", APPLE_NOTE))
    assert maker_findings(result) == {
        "Maker notes are from Apple, but the camera says OPPO": Severity.MEDIUM
    }


def test_shared_formats_are_not_flagged():
    # Leica cameras made with Panasonic write Panasonic maker notes.
    result = analyze_metadata(photo("LEICA", PANASONIC_NOTE))
    assert maker_findings(result) == {"Maker notes from Panasonic found": Severity.INFO}


def test_maker_note_without_signature():
    result = analyze_metadata(photo("samsung", NO_SIGNATURE_NOTE))
    assert result.maker_notes.present
    assert result.maker_notes.signature_maker is None
    assert maker_findings(result) == {"Maker notes from the camera maker found": Severity.INFO}


def test_missing_maker_note_for_a_camera_brand():
    for make in ("Canon", "NIKON CORPORATION", "Apple", "SONY"):
        result = analyze_metadata(photo(make, None))
        assert maker_findings(result) == {"Maker notes are missing": Severity.LOW}, make


def test_missing_maker_note_for_a_phone_is_fine():
    for make in ("OPPO", "Xiaomi", "samsung", None):
        result = analyze_metadata(photo(make, None))
        assert maker_findings(result) == {}, make
        assert result.maker_notes.present is False


# ---------------------------------------------- inside the metadata tool --
def test_raw_block_stays_out_of_the_tags_table():
    result = analyze_metadata(photo("NIKON CORPORATION", NIKON_NOTE))
    assert not any("MakerNote" in name for name in result.tags)
    # ... and the normal tags are still read.
    assert result.tags["Image Make"] == "NIKON CORPORATION"
    assert result.taken_at == "2026-11-30 18:42:07"


def test_broken_maker_note_does_not_lose_the_other_tags():
    # A maker note that claims to be Nikon but is cut off and broken.
    broken = b"Nikon\x00\x02\x10\x00\x00MM\x00\x2a\xff\xff\xff\xff"
    result = analyze_metadata(photo("NIKON CORPORATION", broken))
    assert result.has_exif
    assert result.tags["Image Make"] == "NIKON CORPORATION"
    assert result.maker_notes.signature_maker == "Nikon"
