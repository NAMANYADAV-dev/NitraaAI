"""
test_file_structure.py  -  tests for the "File" group (file_structure.py)
and the two findings the metadata tool makes from it.

WHAT IT CHECKS:
    1. The header reader gets the right facts from JPEG and PNG files
       (encoding process, sub-sampling, sizes, bit depth ...).
    2. Broken or unknown files never crash it: it just returns empty fields.
    3. The metadata tool fills `file` and raises:
         - "Saved as a progressive JPEG"      (only when EXIF names a camera)
         - "Image size differs from the size in EXIF"
       and stays quiet for normal photos and for swapped width/height.

    Every test image is made in memory with Pillow, so no files are needed.
    Run with:   uv run pytest
"""

import io

from PIL import Image

from app.services.forensics.file_structure import analyze_file_structure
from app.services.forensics.metadata import analyze_metadata

PROGRESSIVE = "Saved as a progressive JPEG"
SIZE_MISMATCH = "Image size differs from the size in EXIF"


# ------------------------------------------------------------------ helpers --
def make_jpeg(size=(64, 48), exif=None, **save_options) -> bytes:
    """A small red JPEG. save_options go to Pillow, e.g. progressive=True,
    subsampling=0 (4:4:4), subsampling=1 (4:2:2), subsampling=2 (4:2:0)."""
    buffer = io.BytesIO()
    if exif is not None:
        save_options["exif"] = exif
    Image.new("RGB", size, "red").save(buffer, "JPEG", **save_options)
    return buffer.getvalue()


def make_png(size=(64, 48), mode="RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size).save(buffer, "PNG")
    return buffer.getvalue()


def camera_exif(width=None, height=None) -> Image.Exif:
    """EXIF like a phone writes: make, model and (optionally) the size."""
    exif = Image.Exif()
    exif[0x010F] = "OPPO"       # Make
    exif[0x0110] = "CPH2387"    # Model
    if width and height:
        exif_ifd = exif.get_ifd(0x8769)     # the EXIF sub-block
        exif_ifd[0xA002] = width            # ExifImageWidth
        exif_ifd[0xA003] = height           # ExifImageLength
    return exif


def titles(result) -> list[str]:
    return [finding.title for finding in result.findings]


# --------------------------------------------------------- the header reader --
def test_baseline_jpeg():
    result = analyze_file_structure(make_jpeg(subsampling=2), "image/jpeg")
    assert result.format == "JPEG"
    assert result.encoding_process == "Baseline DCT, Huffman coding"
    assert result.progressive is False
    assert result.bits_per_sample == 8
    assert result.color_components == 3
    assert result.ycbcr_subsampling == "YCbCr4:2:0 (2 2)"
    assert (result.image_width, result.image_height) == (64, 48)


def test_progressive_jpeg():
    result = analyze_file_structure(make_jpeg(progressive=True), "image/jpeg")
    assert result.encoding_process == "Progressive DCT, Huffman coding"
    assert result.progressive is True


def test_jpeg_subsampling_variants():
    # Pillow's subsampling numbers: 0 = 4:4:4, 1 = 4:2:2, 2 = 4:2:0.
    expected = {0: "YCbCr4:4:4 (1 1)", 1: "YCbCr4:2:2 (2 1)", 2: "YCbCr4:2:0 (2 2)"}
    for option, name in expected.items():
        result = analyze_file_structure(make_jpeg(subsampling=option), "image/jpeg")
        assert result.ycbcr_subsampling == name


def test_grayscale_jpeg_has_one_component_and_no_subsampling():
    buffer = io.BytesIO()
    Image.new("L", (40, 30)).save(buffer, "JPEG")
    result = analyze_file_structure(buffer.getvalue(), "image/jpeg")
    assert result.color_components == 1
    assert result.ycbcr_subsampling is None


def test_png_header():
    result = analyze_file_structure(make_png((50, 20), mode="RGBA"), "image/png")
    assert result.format == "PNG"
    assert (result.image_width, result.image_height) == (50, 20)
    assert result.bit_depth == 8
    assert result.color_type == "RGB with Alpha"
    assert result.interlaced is False


def test_broken_and_unknown_files_do_not_crash():
    jpeg = make_jpeg()
    for data, mime in [
        (b"", "image/jpeg"),
        (b"\xff\xd8", "image/jpeg"),
        (jpeg[:30], "image/jpeg"),           # cut off before the frame header
        (b"\xff\xd8\x00\x00garbage", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n", "image/png"),  # PNG with no IHDR
        (jpeg, "image/webp"),                 # format we do not read yet
    ]:
        result = analyze_file_structure(data, mime)
        assert result.format is None


# ---------------------------------------------- inside the metadata tool --
def test_metadata_fills_file_group_even_without_exif():
    result = analyze_metadata(make_png())
    assert result.has_exif is False
    assert result.file.format == "PNG"


def test_normal_camera_photo_has_no_file_warnings():
    data = make_jpeg((64, 48), exif=camera_exif(64, 48))
    result = analyze_metadata(data)
    assert result.file.format == "JPEG"
    assert PROGRESSIVE not in titles(result)
    assert SIZE_MISMATCH not in titles(result)


def test_progressive_jpeg_with_camera_is_flagged():
    result = analyze_metadata(make_jpeg(exif=camera_exif(), progressive=True))
    assert PROGRESSIVE in titles(result)


def test_progressive_jpeg_without_camera_is_not_flagged():
    # No camera claimed, so nothing to contradict: websites save these all the time.
    result = analyze_metadata(make_jpeg(progressive=True))
    assert PROGRESSIVE not in titles(result)


def test_size_mismatch_is_flagged():
    result = analyze_metadata(make_jpeg((64, 48), exif=camera_exif(4000, 3000)))
    finding = next(f for f in result.findings if f.title == SIZE_MISMATCH)
    assert finding.severity == "medium"
    assert finding.evidence == {"header": "64x48", "exif": "4000x3000"}


def test_swapped_width_and_height_is_not_flagged():
    # Some phones write width/height swapped for rotated photos.
    result = analyze_metadata(make_jpeg((64, 48), exif=camera_exif(48, 64)))
    assert SIZE_MISMATCH not in titles(result)
