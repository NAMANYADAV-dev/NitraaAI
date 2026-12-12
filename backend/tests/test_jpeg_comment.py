"""
test_jpeg_comment.py  -  JPEG comments (services/forensics/jpeg_comment.py).

WHAT IT CHECKS:
    1. Known signatures (PHP GD with its quality, JPEGmini, LEADTOOLS,
       ImageMagick, AppleMark) give INFO "Re-saved by ...".
    2. An editor's name gives LOW, dropped by metadata.py when EXIF already
       named an editor.
    3. Any other comment is shown as INFO "JPEG comment: ...".
    4. Several comments, odd text, limits, broken segments and non-JPEGs.
    Run with:   uv run pytest
"""

import io
import struct

import pytest
from PIL import Image

from app.schemas.finding import Severity
from app.services.forensics import jpeg_comment
from app.services.forensics.jpeg_comment import analyze_jpeg_comments
from app.services.forensics.metadata import analyze_metadata


def jpeg(*comments: bytes, exif: bytes | None = None) -> bytes:
    """A small JPEG with COM segments placed right after SOI."""
    buffer = io.BytesIO()
    options = {"exif": exif} if exif else {}
    Image.new("RGB", (64, 48), (90, 120, 160)).save(buffer, "JPEG", **options)
    data = buffer.getvalue()
    segments = b"".join(b"\xff\xfe" + struct.pack(">H", len(c) + 2) + c for c in comments)
    return data[:2] + segments + data[2:]


# ------------------------------------------------------------ 1. re-savers --
@pytest.mark.parametrize("comment, program, quality", [
    (b"CREATOR: gd-jpeg v1.0 (using IJG JPEG v62), quality = 75\n", "PHP GD (a website's image library)", 75),
    (b"CREATOR: gd-jpeg v1.0 (using IJG JPEG v80), default quality\n", "PHP GD (a website's image library)", None),
    (b"Optimized by JPEGmini 3.14.2.84235 0xd4f1b2c8", "JPEGmini (an image optimiser)", None),
    (b"LEAD Technologies Inc. V1.01", "LEADTOOLS (an image library)", None),
    (b"Processed By eBay with ImageMagick, z1.1.0. ||B2", "ImageMagick (an image library)", None),
    (b"AppleMark\n", "AppleMark (old Apple software)", None),
])
def test_resavers(comment, program, quality):
    result = analyze_jpeg_comments(jpeg(comment))
    assert result.program == program
    assert result.quality == quality
    finding = result.findings[0]
    assert finding.severity == Severity.INFO
    assert finding.title == f"Re-saved by {program}" + (f" at quality {quality}" if quality else "")


# --------------------------------------------------------------- 2. editors --
@pytest.mark.parametrize("comment, program", [
    (b"Created with GIMP", "Gimp"),
    (b"Edited in Adobe Photoshop", "Photoshop"),
    (b"Made with Canva", "Canva"),
])
def test_editors(comment, program):
    result = analyze_jpeg_comments(jpeg(comment))
    assert result.program == program
    assert result.findings[0].severity == Severity.LOW
    assert result.findings[0].title == f"JPEG comment says it was made with {program}"


def exif_software(name: str) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "EOS 80D"
    exif[0x0131] = name
    return exif.tobytes()


def test_editor_counted_once_in_metadata():
    titles = [f.title for f in analyze_metadata(jpeg(b"Created with GIMP", exif=exif_software("GIMP 2.10"))).findings]
    assert any(t.startswith("Saved by editing software") for t in titles)
    assert "JPEG comment says it was made with Gimp" not in titles


def test_editor_kept_when_nothing_else_named_it():
    titles = [f.title for f in analyze_metadata(jpeg(b"Created with GIMP", exif=exif_software("Firmware 1.0"))).findings]
    assert "JPEG comment says it was made with Gimp" in titles


# ---------------------------------------------------------- 3. other text --
def test_unknown_comment_is_shown():
    result = analyze_jpeg_comments(jpeg(b"Holiday 2024, beach"))
    assert result.program is None
    assert result.comments == ["Holiday 2024, beach"]
    assert result.findings[0].title == "JPEG comment: Holiday 2024, beach"
    assert result.findings[0].severity == Severity.INFO


def test_text_is_cleaned():
    result = analyze_jpeg_comments(jpeg("नमस्ते\x00\x07 world\r\n".encode("utf-8"), b"caf\xe9"))
    assert result.comments == ["नमस्ते world", "café"]      # UTF-8, then Latin-1


def test_signature_in_a_later_comment_wins():
    result = analyze_jpeg_comments(jpeg(b"hello", b"CREATOR: gd-jpeg v1.0, quality = 90"))
    assert result.comments == ["hello", "CREATOR: gd-jpeg v1.0, quality = 90"]
    assert result.quality == 90


# ------------------------------------------------------ 4. limits and junk --
def test_limits():
    result = analyze_jpeg_comments(jpeg(*[b"x" * 1000] * 15))
    assert len(result.comments) == jpeg_comment.MAX_COMMENTS
    assert all(len(c) == jpeg_comment.MAX_VALUE for c in result.comments)


@pytest.mark.parametrize("data", [
    jpeg(),                                                   # no comment
    jpeg(b"   \x00\x00  "),                                   # only blanks
    b"",
    b"\x89PNG\r\n\x1a\n" + b"\x00" * 50,                     # not a JPEG
    b"\xff\xd8\xff\xfe\xff\xff" + b"short",                  # length past the end
    b"\xff\xd8\xff\xfe\x00\x01",                              # length below 2
    b"\xff\xd8\xff\xda\x00\x08" + b"\xff\xfeCREATOR: gd-jpeg",  # after start of scan: image data
])
def test_nothing_or_junk(data):
    result = analyze_jpeg_comments(data)
    assert result.comments == [] and result.findings == []


def test_quality_out_of_range_is_ignored():
    assert analyze_jpeg_comments(jpeg(b"CREATOR: gd-jpeg v1.0, quality = 900")).quality is None


def test_whole_analysis(client):
    data = jpeg(b"CREATOR: gd-jpeg v1.0 (using IJG JPEG v62), quality = 75")
    response = client.post("/api/analyze", files={"file": ("upload.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    result = response.json()
    assert result["metadata"]["comment"]["quality"] == 75
    assert "Re-saved by PHP GD (a website's image library) at quality 75" in [f["title"] for f in result["findings"]]
