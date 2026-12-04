"""
test_thumbnail.py  -  tests for the EXIF thumbnail check (thumbnail.py)
and how the scoring engine uses it.

WHAT IT CHECKS:
    1. Same picture -> "matches", also when the photo was re-saved, has a
       "rotate me" flag, or is 16:9 with black bars in its 4:3 preview.
    2. Edits the preview reveals:
         a small or a big area painted over -> HIGH "differs in one area" + marker on it
         a completely different picture     -> HIGH "shows a different picture"
         part of the photo cut off          -> MEDIUM "cropped"
         brightened                         -> LOW "colours or brightness changed"
    3. No false alarm on a grainy, detailed photo whose preview was made
       with a different shrinking method.
    4. No preview, or a broken one -> no finding and no crash.
    5. Scoring: a thumbnail HIGH makes the verdict "manipulated".

HOW THE TEST PHOTOS ARE MADE:
    Pillow cannot write an EXIF thumbnail, so `with_thumbnail` builds the
    EXIF block by hand: a tiny TIFF structure with IFD0 (Make, Orientation)
    pointing to IFD1, which says where the preview JPEG starts and how long
    it is. That block goes into the photo as its APP1 segment.

    Run with:   uv run pytest
"""

import io
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

from app.schemas.analysis import Verdict
from app.schemas.finding import Severity
from app.services.forensics.thumbnail import analyze_thumbnail
from app.services.scoring import score_findings

MATCHES = "Thumbnail matches the picture"
ONE_AREA = "Thumbnail differs in one area"
DIFFERENT = "Thumbnail shows a different picture"
CROPPED = "Picture was cropped after it was taken"
COLOURS = "Colours or brightness were changed"


# ------------------------------------------------------------------ helpers --
def scene(w: int = 1200, h: int = 900, variant: int = 0) -> Image.Image:
    """A simple landscape: sky gradient, grass, and (variant 0) a sun and a
    house; (variant 1) a big blue lake instead: a different picture."""
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        d.line([(0, y), (w, y)], fill=(90 + y * 100 // h, 140 + y * 60 // h, 200 - y * 80 // h))
    d.rectangle([0, int(h * 0.65), w, h], fill=(70, 110, 60))
    if variant == 0:
        d.ellipse([int(w * 0.70), int(h * 0.10), int(w * 0.82), int(h * 0.26)], fill=(250, 220, 120))
        d.rectangle([int(w * 0.15), int(h * 0.40), int(w * 0.35), int(h * 0.70)], fill=(150, 80, 60))
        d.polygon([(int(w * 0.12), int(h * 0.40)), (int(w * 0.25), int(h * 0.25)), (int(w * 0.38), int(h * 0.40))],
                  fill=(90, 40, 40))
    else:
        d.ellipse([int(w * 0.10), int(h * 0.50), int(w * 0.60), int(h * 0.95)], fill=(30, 30, 140))
    return img


def jpeg(img: Image.Image, quality: int = 90) -> bytes:
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def preview_of(img: Image.Image, size=(160, 120), resample=Image.Resampling.LANCZOS) -> bytes:
    small = img.copy()
    small.thumbnail(size, resample)
    return jpeg(small, 75)


def with_thumbnail(photo: bytes, preview: bytes, orientation: int = 1) -> bytes:
    """Put an EXIF block holding `preview` as its thumbnail into `photo`."""
    make = b"OPPO\x00"
    ifd0, ifd1 = 8, 8 + 30                       # each IFD: 2 + 2 x 12 + 4 = 30 bytes
    make_at = ifd1 + 30
    preview_at = make_at + len(make)
    tiff = b"MM\x00\x2a" + struct.pack(">I", ifd0)
    tiff += struct.pack(">H", 2)
    tiff += struct.pack(">HHII", 0x010F, 2, len(make), make_at)        # Make
    tiff += struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0)        # Orientation
    tiff += struct.pack(">I", ifd1)                                     # -> IFD1
    tiff += struct.pack(">H", 2)
    tiff += struct.pack(">HHII", 0x0201, 4, 1, preview_at)              # thumbnail starts here
    tiff += struct.pack(">HHII", 0x0202, 4, 1, len(preview))            # ... and is this long
    tiff += struct.pack(">I", 0)
    tiff += make + preview
    app1 = b"Exif\x00\x00" + tiff
    return photo[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + photo[2:]


def paint_over(img: Image.Image, box) -> Image.Image:
    """Cover `box` with sky, the way a "remove object" edit would."""
    edited = img.copy()
    d = ImageDraw.Draw(edited)
    left, top, right, bottom = box
    for y in range(top, bottom):
        d.line([(left, y), (right, y)], fill=(90 + y * 100 // img.height, 140 + y * 60 // img.height, 200 - y * 80 // img.height))
    return edited


def titles(result) -> dict[str, Severity]:
    return {f.title: f.severity for f in result.findings}


ORIGINAL = scene()


# ------------------------------------------------------------ same picture --
def test_same_picture_matches():
    result = analyze_thumbnail(with_thumbnail(jpeg(ORIGINAL), preview_of(ORIGINAL)))
    assert result.has_thumbnail and result.compared
    assert (result.width, result.height) == (160, 120)
    assert result.image.startswith("data:image/png;base64,")
    assert result.correlation > 0.99
    assert titles(result) == {MATCHES: Severity.INFO}


def test_resaved_and_rotated_photos_still_match():
    for photo, orientation in ((jpeg(ORIGINAL, 60), 1), (jpeg(ORIGINAL), 6), (jpeg(ORIGINAL), 3)):
        result = analyze_thumbnail(with_thumbnail(photo, preview_of(ORIGINAL), orientation))
        assert titles(result) == {MATCHES: Severity.INFO}, orientation


def test_letterboxed_preview_of_a_wide_photo_matches():
    wide = scene(1600, 900)
    preview = Image.new("RGB", (160, 120))        # 4:3 preview with black bars
    small = wide.copy()
    small.thumbnail((160, 120))
    preview.paste(small, (0, (120 - small.height) // 2))
    result = analyze_thumbnail(with_thumbnail(jpeg(wide), jpeg(preview, 75)))
    assert result.letterboxed
    assert titles(result) == {MATCHES: Severity.INFO}


def test_no_false_alarm_on_a_grainy_detailed_photo():
    base = np.asarray(scene(1600, 1200), dtype=np.float32)
    yy, xx = np.mgrid[0:1200, 0:1600]
    texture = 18 * np.sin(xx / 7.0) * np.cos(yy / 11.0)
    for seed, resample in ((0, Image.Resampling.LANCZOS), (1, Image.Resampling.NEAREST)):
        noise = np.random.default_rng(seed).normal(0, 12, base.shape)
        photo = Image.fromarray(np.clip(base + texture[..., None] + noise, 0, 255).astype(np.uint8))
        result = analyze_thumbnail(with_thumbnail(jpeg(photo, 70), preview_of(photo, resample=resample)))
        assert titles(result) == {MATCHES: Severity.INFO}, seed


# ------------------------------------------------------------------ edits --
def test_small_area_painted_over():
    edited = ORIGINAL.copy()
    ImageDraw.Draw(edited).rectangle([150, 360, 430, 640], fill=(80, 120, 190))
    result = analyze_thumbnail(with_thumbnail(jpeg(edited), preview_of(ORIGINAL)))
    assert titles(result) == {ONE_AREA: Severity.HIGH}
    marker = result.findings[0].evidence["marker"]
    assert 0.1 < marker["x"] < 0.4 and 0.35 < marker["y"] < 0.75   # on the house


def test_big_area_removed_is_still_one_area():
    # The whole house replaced by sky: about 13 % of the picture. The overall
    # likeness drops, but the rest of the picture still matches, so this is
    # ONE area (with a marker), not a different picture.
    edited = paint_over(ORIGINAL, (120, 198, 480, 630))
    result = analyze_thumbnail(with_thumbnail(jpeg(edited), preview_of(ORIGINAL)))
    assert result.correlation < 0.85
    assert titles(result) == {ONE_AREA: Severity.HIGH}
    assert "marker" in result.findings[0].evidence


def test_different_picture():
    result = analyze_thumbnail(with_thumbnail(jpeg(scene(variant=1)), preview_of(ORIGINAL)))
    assert titles(result) == {DIFFERENT: Severity.HIGH}


def test_cropped_photo():
    cropped = ORIGINAL.crop((360, 0, 1200, 900))   # left 30 % cut off
    result = analyze_thumbnail(with_thumbnail(jpeg(cropped), preview_of(ORIGINAL)))
    assert result.aspect_matches is False
    assert titles(result) == {CROPPED: Severity.MEDIUM}


def test_brightened_photo():
    brighter = ImageEnhance.Brightness(ORIGINAL).enhance(1.35)
    result = analyze_thumbnail(with_thumbnail(jpeg(brighter), preview_of(ORIGINAL)))
    assert titles(result) == {COLOURS: Severity.LOW}


# --------------------------------------------------- nothing to compare --
def test_no_thumbnail():
    result = analyze_thumbnail(jpeg(ORIGINAL))
    assert not result.has_thumbnail
    assert result.findings == []


def test_broken_thumbnail_does_not_crash():
    for preview in (b"\xff\xd8\xff\xe0garbage", b"not a jpeg at all", preview_of(ORIGINAL)[:50]):
        result = analyze_thumbnail(with_thumbnail(jpeg(ORIGINAL), preview))
        assert result.findings == []


def test_png_has_no_thumbnail():
    buffer = io.BytesIO()
    ORIGINAL.save(buffer, "PNG")
    assert analyze_thumbnail(buffer.getvalue()).has_thumbnail is False


# ---------------------------------------------------------------- scoring --
def test_thumbnail_mismatch_makes_it_manipulated():
    edited = paint_over(ORIGINAL, (120, 198, 480, 630))
    result = analyze_thumbnail(with_thumbnail(jpeg(edited), preview_of(ORIGINAL)))
    score = score_findings(result.findings)
    assert score.verdict == Verdict.MANIPULATED
    assert score.reasons == [ONE_AREA]
