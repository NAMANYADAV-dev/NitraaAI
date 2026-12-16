"""
test_stego_structure.py  -  tests for steganography engine 3, Structure (stego_structure.py).

WHAT IT CHECKS:
    1. Clean files stay calm: Pillow PNG / JPEG (baseline, progressive, with
       EXIF, with text chunks, with an ICC profile), a phone-style JPEG with a
       depth map after the end, and an Apple-style iDOT chunk -> one INFO.
    2. Each trick is caught: a ZIP appended after the end (HIGH, and named),
       a ZIP slipped between JPEG segments (HIGH + MEDIUM gap), a wrong PNG
       checksum (MEDIUM), a big unknown chunk (MEDIUM), an EXE inside the
       image data (HIGH).
    3. No double counting with strings.py: plain bytes after the end give
       no Structure finding (strings says that already).
    4. Other formats are not walked; broken files never crash it.
    5. Scoring: a carved file counts as a hiding tool (malicious).

    Run with:   .venv/Scripts/python.exe -m pytest tests/test_stego_structure.py
"""

import io
import struct
import zipfile
import zlib

import numpy as np
from PIL import Image

from app.schemas.analysis import Verdict
from app.services.forensics.stego_structure import analyze_stego_structure
from app.services.scoring import score_findings


def picture(h: int = 120, w: int = 160, seed: int = 1) -> Image.Image:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    arr = np.stack([110 + 60 * np.sin(x / 17 + k) + 40 * np.cos(y / 13 - k) for k in range(3)], -1)
    return Image.fromarray(np.clip(arr + rng.normal(0, 4, arr.shape), 0, 255).astype(np.uint8))


def save(img: Image.Image, fmt: str, **options) -> bytes:
    buffer = io.BytesIO()
    img.save(buffer, fmt, **options)
    return buffer.getvalue()


def a_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("plan.txt", "the plans are in the safe")
    return buffer.getvalue()


def png_chunk(kind: bytes, body: bytes, good_crc: bool = True) -> bytes:
    crc = zlib.crc32(kind + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc if good_crc else crc ^ 1)


def insert_before_iend(png: bytes, chunk: bytes) -> bytes:
    at = png.rindex(b"IEND") - 4
    return png[:at] + chunk + png[at:]


def kinds(result) -> list[str]:
    return [f.severity for f in result.findings]


# ----------------------------------------------------------- clean files --
def test_plain_png_is_built_normally():
    result = analyze_stego_structure(save(picture(), "PNG"))
    assert result.applicable and result.file_type == "PNG"
    assert kinds(result) == ["info"] and result.findings[0].title == "The PNG is built normally"
    assert [b.kind for b in result.blocks][0] == "IHDR" and result.blocks[-1].kind == "IEND"
    assert all(b.crc_ok for b in result.blocks)


def test_png_with_text_and_icc_is_normal():
    from PIL import PngImagePlugin

    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "holiday photo")
    info.add_itxt("Description", "a long description " * 50, zip=True)
    img = picture()
    data = save(img, "PNG", pnginfo=info, icc_profile=b"\x00" * 200)
    assert kinds(analyze_stego_structure(data)) == ["info"]


def test_known_app_chunk_is_listed_not_flagged():
    data = insert_before_iend(save(picture(), "PNG"), png_chunk(b"iDOT", b"\x00" * 28))
    assert kinds(analyze_stego_structure(data)) == ["info"]


def test_small_unknown_chunk_is_only_listed():
    data = insert_before_iend(save(picture(), "PNG"), png_chunk(b"zzZz", b"hello"))
    result = analyze_stego_structure(data)
    assert kinds(result) == ["info"] and "zzZz" in result.findings[0].detail


def test_jpegs_are_built_normally():
    img = picture()
    exif = img.getexif()
    exif[0x010F] = "Canon"
    for data in (save(img, "JPEG", quality=90), save(img, "JPEG", quality=85, progressive=True),
                 save(img, "JPEG", exif=exif.tobytes()), save(img, "JPEG", icc_profile=b"\x01" * 3000)):
        result = analyze_stego_structure(data)
        assert result.file_type == "JPEG" and kinds(result) == ["info"], result.findings
        assert result.gap_bytes == 0 and result.image_end == len(data)


def test_phone_depth_map_after_the_end_is_not_flagged():
    data = save(picture(), "JPEG") + save(picture(60, 80, seed=2), "JPEG")
    result = analyze_stego_structure(data)
    assert result.bytes_after_end > 0 and kinds(result) == ["info"]


# ------------------------------------------------------------ the tricks --
def test_zip_appended_after_the_end_is_named():
    data = save(picture(), "JPEG") + a_zip()
    result = analyze_stego_structure(data)
    assert result.carved[0].kind.startswith("ZIP archive") and result.carved[0].where == "after the end of the image"
    finding = result.findings[0]
    assert finding.severity == "high" and finding.title == "A ZIP archive (or Office / JAR file) is hidden after the end of the image"


def test_zip_after_png_iend_is_found():
    result = analyze_stego_structure(save(picture(), "PNG") + a_zip())
    assert result.carved and result.findings[0].severity == "high"


def test_plain_bytes_after_the_end_are_left_to_strings():
    result = analyze_stego_structure(save(picture(), "JPEG") + b"just some trailing words " * 20)
    assert result.bytes_after_end > 0 and result.carved == [] and kinds(result) == ["info"]


def test_zip_slipped_between_jpeg_segments():
    data = save(picture(), "JPEG")
    at = data.index(b"\xff\xdb")                       # just before the first DQT segment
    data = data[:at] + a_zip() + data[at:]
    result = analyze_stego_structure(data)
    assert result.gap_bytes == len(a_zip())
    assert result.carved and result.carved[0].where == "between blocks"
    assert kinds(result) == ["high", "medium"]
    assert "bytes slipped in between JPEG blocks" in result.findings[1].title


def test_wrong_png_checksum():
    data = insert_before_iend(save(picture(), "PNG"), png_chunk(b"tEXt", b"Comment\x00hi", good_crc=False))
    result = analyze_stego_structure(data)
    assert result.bad_crc == ["tEXt"] and kinds(result) == ["medium"]


def test_big_unknown_png_chunk():
    data = insert_before_iend(save(picture(), "PNG"), png_chunk(b"stEg", bytes(range(256)) * 8))
    result = analyze_stego_structure(data)
    assert kinds(result) == ["medium"] and "'stEg' (2,060 bytes)" in result.findings[0].detail


def test_exe_inside_the_image_data():
    exe = b"MZ" + b"\x90" * 62 + b"This program cannot be run in DOS mode" + b"\x00" * 100
    body = zlib.compress(b"\x00" * 100) + exe                       # IDAT with an EXE stuck inside
    png = save(picture(), "PNG")
    data = insert_before_iend(png, png_chunk(b"IDAT", body))
    result = analyze_stego_structure(data)
    assert result.carved and result.carved[0].where == "inside the image data"
    assert result.carved[0].kind == "Windows program (EXE/DLL)"


def test_real_gzip_after_the_end_is_found():
    import gzip

    result = analyze_stego_structure(save(picture(), "JPEG") + gzip.compress(b"secret notes " * 50))
    assert result.carved and result.carved[0].kind == "gzip archive"


def test_chance_gzip_bytes_are_not_a_file():
    # 1F 8B 08 followed by junk: three chance bytes, as found in real wallpapers.
    from app.services.forensics.stego_structure import _is_gzip

    assert not _is_gzip(b"\x1f\x8b\x08" + bytes(range(3, 60)))
    assert not _is_gzip(b"\x1f\x8b\x08\x00" + b"\xff" * 40)


# ----------------------------------------------------------- robustness --
def test_other_formats_are_not_walked():
    assert analyze_stego_structure(save(picture(), "BMP")).applicable is False
    assert analyze_stego_structure(b"not an image").applicable is False


def test_truncated_files_do_not_crash():
    for data in (save(picture(), "PNG")[:200], save(picture(), "JPEG")[:300], b"\x89PNG\r\n\x1a\n", b"\xff\xd8"):
        analyze_stego_structure(data)


# ----------------------------------------------------------------- scoring --
def test_carved_file_makes_the_verdict_malicious():
    findings = analyze_stego_structure(save(picture(), "JPEG") + a_zip()).findings
    assert score_findings(findings).verdict == Verdict.MALICIOUS


def test_gap_alone_is_suspicious():
    data = save(picture(), "JPEG")
    at = data.index(b"\xff\xdb")
    data = data[:at] + b"secret words here" + data[at:]
    assert score_findings(analyze_stego_structure(data).findings).verdict == Verdict.SUSPICIOUS
