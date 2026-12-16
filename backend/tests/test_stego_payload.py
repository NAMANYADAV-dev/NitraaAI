"""
test_stego_payload.py  -  tests for steganography engine 5, Payload (stego_payload.py).

WHAT IT CHECKS:
    1. describe(): file types, padding, text, code, encrypted-looking bytes,
       binary data; entropy numbers; short pieces never called encrypted.
    2. gather(): pieces from after the end, between JPEG blocks, carved
       files, big unknown PNG chunks and the Pixel engine's bits.
    3. Scoring without double counting: code between JPEG blocks is HIGH
       (nothing else reads it); code after the end is INFO here (strings
       scores it); a clean file gives one INFO "nothing to look into".

    Run with:   .venv/Scripts/python.exe -m pytest tests/test_stego_payload.py
"""

import gzip
import io
import os
import struct
import zipfile
import zlib

import numpy as np
from PIL import Image

from app.services.forensics.stego_payload import analyze_stego_payload, describe, entropy
from app.services.forensics.stego_pixel import RGB_SETS, analyze_stego_pixel
from app.services.forensics.stego_structure import analyze_stego_structure

PHP = b"<?php system($_GET['cmd']); echo 'this server now belongs to someone else'; ?>"


def picture(fmt: str = "JPEG") -> bytes:
    rng = np.random.default_rng(1)
    arr = np.clip(rng.normal(128, 30, (96, 128, 3)), 0, 255).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(arr).save(buffer, fmt)
    return buffer.getvalue()


def run(data: bytes):
    return analyze_stego_payload(data, analyze_stego_structure(data), analyze_stego_pixel(data))


def a_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("plan.txt", "the plans are in the safe")
    return buffer.getvalue()


# --------------------------------------------------------------- describe --
def test_entropy_numbers():
    assert entropy(b"") == 0.0 and entropy(b"aaaa") == 0.0
    assert abs(entropy(bytes(range(256))) - 8.0) < 1e-9


def test_kinds():
    assert describe(a_zip(), "x", 0, 100).kind.startswith("ZIP archive")
    assert describe(gzip.compress(b"hello " * 100), "x", 0, 100).kind == "gzip archive"
    assert describe(b"\x00" * 64, "x", 0, 64).kind == "padding"
    assert describe(PHP, "x", 0, len(PHP)).kind == "program code"
    text = describe(b"Meet me at the old bridge at nine and bring the papers.", "x", 0, 55)
    assert text.kind == "text" and text.preview.startswith("Meet me")
    assert describe(os.urandom(4096), "x", 0, 4096).kind == "encrypted or compressed data"
    assert describe(os.urandom(100), "x", 0, 100).kind == "binary data"     # too short to call encrypted


def test_code_pattern_is_named():
    piece = describe(PHP, "x", 0, len(PHP))
    assert piece.code in ("<?php", "system(") and "<?php" in piece.preview


# ----------------------------------------------------------------- gather --
def test_clean_files_have_nothing_to_look_into():
    for fmt in ("JPEG", "PNG"):
        result = run(picture(fmt))
        assert result.pieces == []
        assert [(f.severity, f.title) for f in result.findings] == [("info", "No hidden data to look into")]


def test_encrypted_bytes_after_the_end():
    result = run(picture() + os.urandom(5000))
    piece = result.pieces[0]
    assert (piece.source, piece.kind, piece.size) == ("after the end", "encrypted or compressed data", 5000)
    assert piece.entropy > 7.9
    finding = result.findings[0]
    assert finding.severity == "info" and "steghide" in finding.detail


def test_zip_after_the_end_is_named_once_as_a_carved_file():
    data = picture() + a_zip()
    result = run(data)
    assert [p.source for p in result.pieces] == ["carved file (after the end of the image)"]
    assert result.pieces[0].kind.startswith("ZIP archive")


def test_code_after_the_end_is_info_here():
    # strings.py already gives this a HIGH finding: no second one.
    result = run(picture() + PHP)
    assert result.pieces[0].kind == "program code"
    assert [f.severity for f in result.findings] == ["info"]


def test_code_between_jpeg_blocks_is_high():
    data = picture()
    at = data.index(b"\xff\xdb")
    result = run(data[:at] + PHP + data[at:])
    assert result.pieces[0].source == "between JPEG blocks" and result.pieces[0].kind == "program code"
    finding = result.findings[0]
    assert finding.severity == "high" and finding.title == "Program code is hidden where no viewer looks"


def test_big_unknown_png_chunk_is_described():
    png = picture("PNG")
    body = os.urandom(3000)
    chunk = struct.pack(">I", len(body)) + b"stEg" + body + struct.pack(">I", zlib.crc32(b"stEg" + body) & 0xFFFFFFFF)
    at = png.rindex(b"IEND") - 4
    result = run(png[:at] + chunk + png[at:])
    piece = result.pieces[0]
    assert (piece.source, piece.kind, piece.size) == ("unknown PNG chunk", "encrypted or compressed data", 3000)


def test_pixel_bits_are_described():
    import sys

    sys.path.insert(0, os.path.dirname(__file__))
    from test_stego_pixel import MESSAGE, hide, photo, png

    data = png(hide(photo(), MESSAGE, RGB_SETS["rgb"]))
    result = run(data)
    piece = [p for p in result.pieces if p.source.startswith("lowest pixel bits")][0]
    assert piece.kind == "text" and piece.preview.startswith("Meet me at the old bridge")
    assert piece.offset is None
    assert [f.severity for f in result.findings] == ["info"]     # the Pixel engine scores it already
