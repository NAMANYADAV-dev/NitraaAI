"""
test_copy_move.py  -  tests for the copy-move (clone) check (copy_move.py).

WHAT IT CHECKS:
    1. Clean photos -> "No copied areas found", never a clone.
    2. A copied-and-pasted area is found:
         moved by an ODD distance (lands between pixels once the photo is
         shrunk - the case the old version missed)  -> found, HIGH
         re-saved at JPEG quality 70                 -> still found
         saved as PNG                                -> found
       and the reported distance and both positions are right.
    3. Repeating patterns (tiles, bricks) are NOT called clones, but the
       tool says it saw a pattern.
    4. Tiny or unreadable images -> not applicable, no crash.
    5. The preview is a PNG data URL, and markers are in the photo's
       upright orientation (EXIF "rotate me" flag applied).
    6. Scoring: one clone alone makes the image "manipulated"; a clean
       photo's "no copied areas" note adds nothing.
    7. /api/analyze runs it and returns its result in `copy_move`.

    Test photos are made in memory: smooth "natural" texture at several
    sizes (big shapes down to fine grain), so every part of the photo is
    different - like a real scene, and unlike a drawing.
    Run with:   uv run pytest
"""

import io
from functools import lru_cache

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.schemas.analysis import Verdict
from app.schemas.finding import Severity
from app.services.forensics.copy_move import CopyMoveResult, analyze_copy_move
from app.services.scoring import score_findings

TWICE = "Part of the image appears twice"
NONE_FOUND = "No copied areas found"
PATTERN = "Repeating pattern, but no copied area"

W, H = 1200, 900          # bigger than 640, so the tool shrinks it (the hard case)

# The copied square: taken from SRC, pasted at DST (row, column), SIZE px.
SRC = (100, 120)
DST = (520, 781)          # 661 px across: an odd shift, lands between pixels
SIZE = 180
SHIFT_X, SHIFT_Y = DST[1] - SRC[1], DST[0] - SRC[0]


# ------------------------------------------------------------------ helpers --
def natural(seed: int) -> np.ndarray:
    """Texture made of noise at four sizes, from big shapes to fine grain."""
    rng = np.random.default_rng(seed)
    out = np.zeros((H, W, 3))
    for step, amount in ((64, 60), (16, 30), (4, 15), (1, 6)):
        small = rng.normal(0, 1, (H // step + 2, W // step + 2, 3))
        small = Image.fromarray(((small + 4) * 30).clip(0, 255).astype(np.uint8))
        big = np.asarray(small.resize((W + 2 * step, H + 2 * step), Image.Resampling.BICUBIC), float)
        out += (big[:H, :W] / 30 - 4) * amount
    return (out + (120, 110, 90)).clip(0, 255)


def with_clone(photo: np.ndarray) -> np.ndarray:
    edited = photo.copy()
    edited[DST[0] : DST[0] + SIZE, DST[1] : DST[1] + SIZE] = photo[SRC[0] : SRC[0] + SIZE, SRC[1] : SRC[1] + SIZE]
    return edited


def tiles() -> np.ndarray:
    """Black-and-white tiles with a little grain."""
    yy, xx = np.mgrid[0:H, 0:W]
    grey = 128 + 60 * np.sign(np.sin(xx / 12.0)) * np.sign(np.sin(yy / 12.0))
    grey = grey + np.random.default_rng(1).normal(0, 3, (H, W))
    return np.repeat(grey[..., None], 3, axis=2).clip(0, 255)


def bricks() -> np.ndarray:
    """Brick wall: rows of bricks, every other row moved half a brick."""
    yy, xx = np.mgrid[0:H, 0:W]
    brick = ((xx + 20 * (yy // 40 % 2)) % 80 < 74) & (yy % 40 < 36)
    grey = 120 + 50 * brick + np.random.default_rng(2).normal(0, 3, (H, W))
    return np.repeat(grey[..., None], 3, axis=2).clip(0, 255)


def save(photo: np.ndarray, fmt: str = "JPEG", quality: int = 90, exif: Image.Exif | None = None) -> bytes:
    buffer = io.BytesIO()
    options = {"quality": quality} if fmt == "JPEG" else {}
    if exif is not None:
        options["exif"] = exif
    Image.fromarray(photo.astype(np.uint8)).save(buffer, fmt, **options)
    return buffer.getvalue()


PHOTO = natural(0)


@lru_cache
def cloned(fmt: str = "JPEG", quality: int = 90):
    """Each check takes about a second, so every case is run only once."""
    return analyze_copy_move(save(with_clone(PHOTO), fmt, quality))


def near(point: dict, row: int, col: int) -> bool:
    """Is a 0-1 marker inside the MIDDLE HALF of the copied square at (row, col)?
    The marker is the centre of the blocks that matched; blocks along the
    copy's border only partly overlap it, so it can sit a little off the
    exact centre (up to ~22 px here), but always well inside the copy."""
    return abs(point["x"] * W - (col + SIZE / 2)) < SIZE / 4 and abs(point["y"] * H - (row + SIZE / 2)) < SIZE / 4


# ---------------------------------------------------------- clean photos --
def test_clean_photos_have_no_clone():
    for seed, quality in ((0, 90), (1, 70), (2, 95)):
        result = analyze_copy_move(save(natural(seed), quality=quality))
        assert result.applicable
        assert result.clones == [], (seed, quality)
        assert [f.title for f in result.findings] == [NONE_FOUND]
        assert result.image is None             # nothing to colour in


# ------------------------------------------------------------------ clones --
def test_clone_moved_an_odd_distance_is_found():
    result = cloned()
    assert len(result.clones) == 1
    clone = result.clones[0]
    assert abs(clone.shift_x - SHIFT_X) <= 3 and abs(clone.shift_y - SHIFT_Y) <= 3
    # A = the upper copy (the source here), B = the lower one.
    assert near({"x": clone.a_x, "y": clone.a_y}, *SRC)
    assert near({"x": clone.b_x, "y": clone.b_y}, *DST)
    # Each copy covers about (180 x 180) / (1200 x 900) = 3% of the photo.
    assert 0.015 < clone.area_share < 0.04


def test_clone_finding_is_high_with_both_positions():
    findings = cloned().findings
    assert [f.title for f in findings] == [TWICE]
    finding = findings[0]
    assert finding.tool == "copy-move"
    assert finding.severity == Severity.HIGH
    assert near(finding.evidence["marker"], *SRC)
    assert near(finding.evidence["other_copy"], *DST)
    assert finding.evidence["matching_blocks"] >= 200


def test_clone_resaved_at_low_quality_is_found():
    result = cloned(quality=70)
    assert len(result.clones) == 1
    assert abs(result.clones[0].shift_x - SHIFT_X) <= 3


def test_clone_in_a_png_is_found():
    result = cloned("PNG")
    assert len(result.clones) == 1
    assert abs(result.clones[0].shift_y - SHIFT_Y) <= 3


def test_preview_is_a_webp():
    assert cloned().image.startswith("data:image/webp;base64,")


# ---------------------------------------------------------------- patterns --
def test_repeating_patterns_are_not_clones():
    for name, photo in (("tiles", tiles()), ("bricks", bricks())):
        result = analyze_copy_move(save(photo))
        assert result.clones == [], name
        assert result.pattern_detected, name
        assert [f.title for f in result.findings] == [PATTERN], name


# --------------------------------------------------------- cannot check --
def test_tiny_and_broken_images():
    tiny = analyze_copy_move(save(PHOTO[:40, :40]))
    assert not tiny.applicable and tiny.findings == []
    broken = analyze_copy_move(b"\xff\xd8\xff\xe0 not really a jpeg")
    assert not broken.applicable and broken.findings == []


# ------------------------------------------------------------- orientation --
def test_markers_follow_the_rotate_flag():
    """Stored sideways with "rotate 90" (orientation 6): the browser shows it
    upright, so the markers must be where the copies are in the UPRIGHT photo."""
    stored = np.rot90(with_clone(PHOTO), k=1).copy()   # stored turned left
    exif = Image.Exif()
    exif[0x0112] = 6                                    # "turn right to view"
    result = analyze_copy_move(save(stored, exif=exif))
    assert len(result.clones) == 1
    clone = result.clones[0]
    assert near({"x": clone.a_x, "y": clone.a_y}, *SRC)
    assert near({"x": clone.b_x, "y": clone.b_y}, *DST)


# ---------------------------------------------------------------- scoring --
def test_one_clone_alone_is_manipulated():
    score = score_findings(cloned().findings)
    assert score.verdict == Verdict.MANIPULATED
    assert score.reasons == [TWICE]


def test_no_clone_adds_nothing_to_the_score():
    score = score_findings(analyze_copy_move(save(PHOTO)).findings)
    assert score.verdict == Verdict.AUTHENTIC
    assert score.risk_score == 0


# -------------------------------------------------------------------- API --
def test_api_returns_the_copy_move_result(client):
    upload = {"file": ("clone.jpg", save(with_clone(PHOTO)), "image/jpeg")}
    response = client.post("/api/analyze", files=upload)
    assert response.status_code == 200
    body = response.json()
    assert body["copy_move"]["applicable"] is True
    assert len(body["copy_move"]["clones"]) == 1
    assert any(f["tool"] == "copy-move" and f["severity"] == "high" for f in body["findings"])
    assert body["verdict"] == "manipulated"


# ------------------------------------------------ drawn graphics (text) --
def drawn_sign(fmt: str = "JPEG", quality: int = 90) -> CopyMoveResult:
    """A flat drawing like the one that once got a HIGH finding: sky, a
    building, and a road sign whose letters repeat ("GOLDEN TEMPLE ROAD":
    E, L and O appear more than once, pixel-identical)."""
    picture = Image.new("RGB", (1200, 800), (90, 150, 210))
    draw = ImageDraw.Draw(picture)
    draw.rectangle([0, 560, 1200, 800], fill=(120, 110, 100))
    draw.rectangle([380, 250, 820, 560], fill=(214, 176, 60))
    draw.ellipse([500, 130, 700, 330], fill=(230, 190, 70))
    draw.rectangle([250, 600, 950, 700], fill=(20, 90, 40))
    draw.text((290, 620), "GOLDEN TEMPLE ROAD", fill="white", font=ImageFont.load_default(size=56))
    buffer = io.BytesIO()
    picture.save(buffer, fmt, **({"quality": quality} if fmt == "JPEG" else {}))
    return analyze_copy_move(buffer.getvalue())


@pytest.mark.parametrize("fmt, quality", [("JPEG", 95), ("JPEG", 75), ("PNG", 0)])
def test_repeated_letters_are_low_not_high(fmt, quality):
    result = drawn_sign(fmt, quality)
    assert result.clones, "the repeated letters should still be seen"
    assert all(c.graphic and c.flat_share > 0.3 for c in result.clones)
    assert {f.severity for f in result.findings} == {Severity.LOW}
    assert all(f.title.startswith("A shape repeats in a drawn graphic") for f in result.findings)
    assert "copied digit" in result.findings[0].detail
    assert score_findings(result.findings).verdict != Verdict.MANIPULATED


@pytest.mark.parametrize("fmt, quality", [("JPEG", 90), ("JPEG", 50), ("PNG", 90)])
def test_real_clones_are_not_mistaken_for_graphics(fmt, quality):
    clone = cloned(fmt, quality).clones[0]
    assert clone.flat_share < 0.01           # camera-like grain everywhere
    assert clone.graphic is False
    assert cloned(fmt, quality).findings[0].severity == Severity.HIGH
