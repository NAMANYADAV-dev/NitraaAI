"""
test_heic.py  -  HEIC/HEIF support (core/heif.py, the security gate, the
digest and metadata tools, and a whole analysis).

THE TEST FILE: tests/fixtures/iphone-test.heic, a 640 x 480 picture made
for these tests (not a real photo), with iPhone-style EXIF (Apple iPhone 15
Pro, iOS 17.4, taken 2024-03-01 10:20:00 +05:30, GPS 31.620167 N 74.875 E)
and a small XMP block. It was written with pillow-heif in a separate
throwaway environment: the project itself only has pi-heif, which can read
HEIC but not write it.

WHAT IT CHECKS:
    1. sniff_heif: HEIC / HEIF told apart by the ftyp box's brands; AVIF,
       junk and cut files are not HEIF.
    2. heif_exif: the EXIF block comes out as plain TIFF bytes.
    3. The gate: HEIC is accepted even where libmagic does not know it,
       AVIF and fake HEIC are refused, the pixel limit still applies.
    4. digest: .heic/.heif/.hif are right names for HEIC; .jpg is not.
    5. metadata: camera, dates with time zone, GPS and XMP are read.
    6. A whole analysis: 200, the right tools apply, JPEG-only tools say so.
    7. browser_preview: a clean JPEG copy for HEIC / TIFF, none for JPEG etc.
    Run with:   uv run pytest
"""

import base64
import io
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image

from app.core import file_validation
from app.core.config import Settings
from app.core.heif import browser_preview, heif_exif, sniff_heif
from app.core.file_validation import validate_image
from app.services.forensics.digest import analyze_digest
from app.services.forensics.metadata import analyze_metadata

HEIC = (Path(__file__).parent / "fixtures" / "iphone-test.heic").read_bytes()


def ftyp(major: bytes, *compatible: bytes, size: int | None = None) -> bytes:
    """An ftyp box (plus some padding), as at the start of HEIF/AVIF files."""
    body = b"ftyp" + major + b"\x00\x00\x00\x00" + b"".join(compatible)
    length = size if size is not None else 4 + len(body)
    return length.to_bytes(4, "big") + body + b"\x00" * 64


# --------------------------------------------------------- 1. sniff_heif --
def test_the_test_file_is_heic():
    assert sniff_heif(HEIC) == "image/heic"


@pytest.mark.parametrize("major, compatible, expected", [
    (b"heic", (b"mif1", b"heic"), "image/heic"),
    (b"heix", (), "image/heic"),
    (b"mif1", (b"heic",), "image/heic"),          # iPhones often say mif1 first
    (b"hevc", (), "image/heic"),                  # a sequence (burst / live)
    (b"mif1", (b"miaf",), "image/heif"),
    (b"msf1", (), "image/heif"),
    (b"avif", (b"mif1", b"miaf"), None),          # AVIF is not accepted here
    (b"mif1", (b"avif",), None),
    (b"isom", (b"mp42",), None),                  # an MP4 video
    (b"qt  ", (), None),                          # a QuickTime movie
])
def test_brands(major, compatible, expected):
    assert sniff_heif(ftyp(major, *compatible)) == expected


@pytest.mark.parametrize("data", [
    b"",
    b"\x00\x00\x00\x18ftyp",                          # cut short
    b"\x00\x00\x00\x18moovheic" + b"\x00" * 40,       # not an ftyp box
    ftyp(b"heic", size=8),                            # box smaller than possible
    ftyp(b"heic", size=10_000),                       # box bigger than the file
    b"\xff\xd8\xff\xe0" + b"\x00" * 60,               # a JPEG
])
def test_not_heif(data):
    assert sniff_heif(data) is None


# ---------------------------------------------------------- 2. heif_exif --
def test_exif_comes_out_as_tiff():
    exif = heif_exif(HEIC)
    assert exif is not None
    assert exif[:4] in (b"II*\x00", b"MM\x00*")
    assert b"iPhone 15 Pro" in exif


@pytest.mark.parametrize("data", [
    b"\xff\xd8\xff\xe0" + b"\x00" * 60,               # not HEIF: nothing to do
    ftyp(b"heic") + b"junk" * 50,                     # HEIF header, broken body
    HEIC[:200],                                       # cut short
])
def test_no_exif_from_other_or_broken_files(data):
    assert heif_exif(data) is None


def test_pillow_can_open_heic():
    with Image.open(io.BytesIO(HEIC)) as img:
        assert img.format == "HEIF"
        assert img.size == (640, 480)
        img.load()
        assert img.getpixel((320, 240)) is not None


# ---------------------------------------------------------- 3. the gate --
def test_gate_accepts_heic():
    info = validate_image(HEIC, filename="IMG_2041.HEIC")
    assert info.mime_type == "image/heic"
    assert info.format == "HEIF"
    assert (info.width, info.height) == (640, 480)
    assert info.filename == "IMG_2041.HEIC"


def test_gate_accepts_heic_when_libmagic_does_not_know_it(monkeypatch):
    # The Windows libmagic answers "application/octet-stream" for HEIC.
    monkeypatch.setattr(file_validation.magic, "from_buffer", lambda data, mime: "application/octet-stream")
    assert validate_image(HEIC, filename="x.heic").mime_type == "image/heic"


def test_gate_trusts_libmagic_when_it_knows_heic(monkeypatch):
    monkeypatch.setattr(file_validation.magic, "from_buffer", lambda data, mime: "image/heif")
    assert validate_image(HEIC, filename="x.heif").mime_type == "image/heif"


def test_gate_refuses_avif(monkeypatch):
    monkeypatch.setattr(file_validation.magic, "from_buffer", lambda data, mime: "application/octet-stream")
    with pytest.raises(HTTPException) as error:
        validate_image(ftyp(b"avif", b"mif1"), filename="x.avif")
    assert error.value.status_code == 415


def test_gate_refuses_fake_heic():
    with pytest.raises(HTTPException) as error:
        validate_image(ftyp(b"heic", b"mif1") + b"not really an image" * 20, filename="fake.heic")
    assert error.value.status_code in (400, 415)


def test_gate_refuses_cut_heic():
    with pytest.raises(HTTPException) as error:
        validate_image(HEIC[: len(HEIC) // 3], filename="cut.heic")
    assert error.value.status_code == 400


def test_pixel_limit_applies_to_heic(monkeypatch):
    monkeypatch.setattr(file_validation, "get_settings", lambda: Settings(_env_file=None, max_image_pixels=1000))
    with pytest.raises(HTTPException) as error:
        validate_image(HEIC, filename="big.heic")
    assert error.value.status_code == 400
    assert "too large" in error.value.detail


def test_error_message_lists_heic(monkeypatch):
    monkeypatch.setattr(file_validation.magic, "from_buffer", lambda data, mime: "application/pdf")
    with pytest.raises(HTTPException) as error:
        validate_image(b"%PDF-1.7 not an image", filename="x.pdf")
    assert "HEIC" in error.value.detail


# -------------------------------------------------------------- 4. digest --
@pytest.mark.parametrize("name", ["IMG_2041.HEIC", "photo.heic", "photo.heif", "photo.hif"])
def test_heic_names_are_right(name):
    result = analyze_digest(HEIC, name, "image/heic")
    assert not any("but the file is really" in f.title for f in result.findings)


def test_heic_named_jpg_is_flagged():
    result = analyze_digest(HEIC, "photo.jpg", "image/heic")
    assert any(f.title == "Name says .jpg, but the file is really image/heic" for f in result.findings)


# ------------------------------------------------------------ 5. metadata --
def test_metadata_of_heic():
    result = analyze_metadata(HEIC)
    assert result.has_exif
    assert (result.camera_make, result.camera_model, result.software) == ("Apple", "iPhone 15 Pro", "17.4")
    assert result.taken_at == "2024-03-01 10:20:00 +05:30"
    assert result.gps is not None
    assert result.gps.latitude == pytest.approx(31.620167, abs=1e-5)
    assert result.gps.longitude == pytest.approx(74.875, abs=1e-5)
    assert result.xmp.present and result.xmp.creator_tool == "17.4"
    titles = [f.title for f in result.findings]
    assert "Taken with Apple iPhone 15 Pro" in titles
    assert "No camera metadata found" not in titles


# ----------------------------------------------------- 6. a whole analysis --
def test_whole_analysis_of_heic(client):
    response = client.post("/api/analyze", files={"file": ("IMG_2041.HEIC", HEIC, "image/heic")})
    assert response.status_code == 200
    result = response.json()
    assert result["file"]["mime_type"] == "image/heic"
    assert result["file"]["format"] == "HEIF"
    # Tools that work on any picture ran on it.
    for tool in ("ela", "noise", "copy_move", "histogram", "luminance_gradient", "pca"):
        assert result[tool]["applicable"] is True, tool
    # JPEG-only tools say they do not apply.
    assert result["jpeg_quality"]["is_jpeg"] is False
    assert result["jpeg_ghost"]["applicable"] is False
    # Metadata and GPS.
    assert result["metadata"]["camera_model"] == "iPhone 15 Pro"
    assert result["gps"]["latitude"] == pytest.approx(31.620167, abs=1e-5)
    titles = [f["title"] for f in result["findings"]]
    assert not any("but the file is really" in t for t in titles)
    assert result["verdict"] != "unchecked"


# ------------------------------------------------------ 7. browser_preview --
def decode_preview(url: str) -> Image.Image:
    assert url.startswith("data:image/jpeg;base64,")
    return Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))


def picture_bytes(fmt: str, size=(300, 200), mode="RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 60, 40) if mode == "RGB" else (200, 60, 40, 0)).save(buffer, format=fmt)
    return buffer.getvalue()


def test_preview_of_heic():
    preview = decode_preview(browser_preview(HEIC, "image/heic"))
    assert preview.format == "JPEG"
    assert preview.size == (640, 480)              # small: kept as it is


def test_preview_has_no_metadata():
    raw = base64.b64decode(browser_preview(HEIC, "image/heic").split(",", 1)[1])
    assert b"Exif" not in raw and b"iPhone" not in raw and b"xmpmeta" not in raw


def test_preview_keeps_the_shape_when_shrunk(monkeypatch):
    from app.core import heif
    monkeypatch.setattr(heif, "PREVIEW_MAX_SIDE", 320)
    preview = decode_preview(browser_preview(HEIC, "image/heic"))
    assert preview.size == (320, 240)


def test_preview_of_tiff_with_transparency():
    preview = decode_preview(browser_preview(picture_bytes("TIFF", mode="RGBA"), "image/tiff"))
    assert preview.mode == "RGB"
    assert preview.getpixel((10, 10)) == pytest.approx((255, 255, 255), abs=3)   # see-through -> white


@pytest.mark.parametrize("fmt, mime", [("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp"),
                                       ("GIF", "image/gif"), ("BMP", "image/bmp")])
def test_no_preview_for_types_browsers_show(fmt, mime):
    assert browser_preview(picture_bytes(fmt), mime) is None


def test_broken_file_gives_no_preview():
    assert browser_preview(HEIC[:300], "image/heic") is None


def test_analysis_sends_preview_only_when_needed(client, png_bytes):
    heic = client.post("/api/analyze", files={"file": ("a.heic", HEIC, "image/heic")}).json()
    png = client.post("/api/analyze", files={"file": ("a.png", png_bytes, "image/png")}).json()
    assert heic["preview"].startswith("data:image/jpeg;base64,")
    assert png["preview"] is None
