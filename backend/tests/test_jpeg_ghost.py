"""
test_jpeg_ghost.py  -  tests for the JPEG ghost check (jpeg_ghost.py).

WHAT IT CHECKS:
    1. Photos saved once -> "Every part has the same JPEG history".
    2. A photo saved twice (lower quality first) -> "saved as a JPEG
       before", with the earlier quality, also when it falls between two
       tested qualities. Only INFO: re-saving is common and innocent.
    3. Pasted pieces are found, with a MEDIUM finding and a marker:
         a piece that LACKS the ghost the rest of the photo has
         a piece that HAS its own ghost (pasted from another JPEG)
    4. No false alarm when the history was wiped or cannot be seen:
         a piece moved off the 8 x 8 grid, a photo cropped by a few pixels
         between saves, a photo saved high then low.
    5. Not applicable / honest "cannot tell": PNG, tiny or broken files,
       last save at a very low quality, an almost flat picture.
    6. The ghost map is a PNG data URL, and markers are in the photo's
       upright orientation (EXIF "rotate me" flag applied).
    7. Scoring: one ghost area alone is "suspicious", never "manipulated";
       agreeing with another editing tool makes it "manipulated"; the
       "saved before" note adds nothing.
    8. /api/analyze runs it and returns its result in `jpeg_ghost`.

    Test photos are made in memory: smooth "natural" texture at several
    sizes, so every part of the photo is different, like a real scene.
    Run with:   uv run pytest
"""

import io
from functools import lru_cache

import numpy as np
from PIL import Image

from app.schemas.analysis import Verdict
from app.schemas.finding import Finding, Severity
from app.services.forensics.jpeg_ghost import analyze_jpeg_ghost
from app.services.scoring import score_findings

SAME = "Every part has the same JPEG history"
SAVED_BEFORE = "Photo was saved as a JPEG before"
DIFFERENT = "Area with a different JPEG history"

W, H = 1600, 1200
# The pasted piece: rows 400-720, columns 640-960 (on the 8 x 8 grid).
TOP, LEFT, SIZE = 400, 640, 320


# ------------------------------------------------------------------ helpers --
@lru_cache
def natural(seed: int) -> np.ndarray:
    """Texture made of noise at four sizes, from big shapes to fine grain."""
    rng = np.random.default_rng(seed)
    out = np.zeros((H, W, 3))
    for step, amount in ((64, 60), (16, 30), (4, 15), (1, 6)):
        small = rng.normal(0, 1, (H // step + 2, W // step + 2, 3))
        small = Image.fromarray(((small + 4) * 30).clip(0, 255).astype(np.uint8))
        big = np.asarray(small.resize((W + 2 * step, H + 2 * step), Image.Resampling.BICUBIC), float)
        out += (big[:H, :W] / 30 - 4) * amount
    out = (out + (120, 110, 90)).clip(0, 255)
    out.flags.writeable = False            # cached: nobody may change it
    return out


def save(photo: np.ndarray, quality: int = 90, fmt: str = "JPEG", exif: Image.Exif | None = None) -> bytes:
    buffer = io.BytesIO()
    options = {"quality": quality} if fmt == "JPEG" else {}
    if exif is not None:
        options["exif"] = exif
    Image.fromarray(np.asarray(photo).astype(np.uint8)).save(buffer, fmt, **options)
    return buffer.getvalue()


def saved_at(photo: np.ndarray, quality: int) -> np.ndarray:
    """The photo as it looks after one JPEG save (its 'history')."""
    return np.asarray(Image.open(io.BytesIO(save(photo, quality))).convert("RGB"), float)


def paste(base: np.ndarray, piece_from: np.ndarray, top: int = TOP, left: int = LEFT) -> np.ndarray:
    edited = np.array(base, dtype=float)
    edited[top : top + SIZE, left : left + SIZE] = piece_from[TOP : TOP + SIZE, LEFT : LEFT + SIZE]
    return edited


PHOTO, OTHER = natural(0), natural(50)


@lru_cache
def base60_fresh_piece():
    """Photo saved at 60, a piece of an unsaved picture pasted in, saved at 90."""
    return analyze_jpeg_ghost(save(paste(saved_at(PHOTO, 60), OTHER), 90))


@lru_cache
def piece_from_jpeg60():
    """Unsaved photo, a piece of a JPEG saved at 60 pasted in, saved at 90."""
    return analyze_jpeg_ghost(save(paste(PHOTO, saved_at(OTHER, 60)), 90))


def on_piece(area) -> bool:
    """Is the marker inside the middle half of the pasted piece?"""
    return abs(area.x * W - (LEFT + SIZE / 2)) < SIZE / 4 and abs(area.y * H - (TOP + SIZE / 2)) < SIZE / 4


def titles(result) -> list[str]:
    return [f.title for f in result.findings]


# ---------------------------------------------------------- saved once --
def test_photos_saved_once_have_one_history():
    for seed, quality in ((0, 90), (1, 75), (2, 95)):
        result = analyze_jpeg_ghost(save(natural(seed), quality))
        assert result.applicable
        assert abs(result.last_quality - quality) <= 1
        assert result.earlier_quality is None, (seed, quality)
        assert result.areas == []
        assert titles(result) == [SAME]


# ---------------------------------------------------------- saved twice --
def test_photo_saved_twice_shows_the_earlier_quality():
    for first, last in ((60, 90), (51, 88), (80, 95)):     # 51: between two tested qualities
        result = analyze_jpeg_ghost(save(saved_at(PHOTO, first), last))
        assert result.earlier_quality is not None, (first, last)
        assert abs(result.earlier_quality - first) <= 2
        assert result.ghost_share > 0.5
        assert result.areas == []
        assert titles(result) == [SAVED_BEFORE, SAME]
        assert all(f.severity == Severity.INFO for f in result.findings)


def test_ghost_map_is_a_webp_at_the_earlier_quality():
    result = analyze_jpeg_ghost(save(saved_at(PHOTO, 60), 90))
    assert result.image.startswith("data:image/webp;base64,")
    assert result.map_quality == result.earlier_quality


# ---------------------------------------------------------- pasted pieces --
def test_piece_without_the_photos_ghost_is_found():
    result = base60_fresh_piece()
    assert result.earlier_quality == 60
    assert len(result.areas) == 1
    area = result.areas[0]
    assert area.ghost_quality is None                      # it LACKS the ghost
    assert on_piece(area)
    # The piece covers 320 x 320 / (1600 x 1200) = 5.3 % of the photo.
    assert 0.03 < area.area_share < 0.09


def test_piece_with_its_own_ghost_is_found():
    result = piece_from_jpeg60()
    assert result.earlier_quality is None                  # the photo itself has no ghost
    assert len(result.areas) == 1
    area = result.areas[0]
    assert abs(area.ghost_quality - 60) <= 2               # it HAS one
    assert on_piece(area)


def test_area_finding_is_medium_with_a_marker():
    for result in (base60_fresh_piece(), piece_from_jpeg60()):
        found = [f for f in result.findings if f.title == DIFFERENT]
        assert len(found) == 1
        finding = found[0]
        assert finding.tool == "jpeg-ghost"
        assert finding.severity == Severity.MEDIUM
        marker = finding.evidence["marker"]
        assert marker == {"x": result.areas[0].x, "y": result.areas[0].y}


# ------------------------------------------------------- no false alarms --
def test_piece_moved_off_the_grid_is_missed_without_false_alarm():
    """Honest limit: a piece moved by 3 px loses its ghost. It must then say
    'same history', not point at some random other area."""
    result = analyze_jpeg_ghost(save(paste(PHOTO, saved_at(OTHER, 60), TOP + 3, LEFT + 3), 90))
    assert result.areas == []


def test_wiped_or_invisible_history_gives_no_area():
    cropped = saved_at(PHOTO, 60)[3:, 5:]                  # cut off the grid between saves
    high_then_low = saved_at(PHOTO, 90)                     # an earlier save at a HIGHER quality
    for name, data in (("cropped", save(cropped, 90)), ("high then low", save(high_then_low, 70))):
        result = analyze_jpeg_ghost(data)
        assert result.areas == [], name
        assert SAME in titles(result), name


# --------------------------------------------------------- cannot check --
def test_png_tiny_and_broken_are_not_applicable():
    for data in (
        save(PHOTO, fmt="PNG"),
        save(PHOTO[:64, :64], 90),
        b"\xff\xd8\xff\xe0 not really a jpeg",
    ):
        result = analyze_jpeg_ghost(data)
        assert not result.applicable and result.findings == []


def test_very_low_last_quality_cannot_be_checked():
    result = analyze_jpeg_ghost(save(PHOTO, 36))
    assert result.applicable
    assert titles(result) == ["Saved at too low a quality to look for earlier saves"]


def test_almost_flat_picture_cannot_be_checked():
    yy, xx = np.mgrid[0:H, 0:W]
    flat = np.repeat((60 + 120 * xx / W + 0 * yy)[..., None], 3, axis=2)
    result = analyze_jpeg_ghost(save(flat, 90))
    assert titles(result) == ["Too little detail to look for ghosts"]


# ------------------------------------------------------------- orientation --
def test_markers_follow_the_rotate_flag():
    """Stored sideways with "rotate 90" (orientation 6). A phone saves in the
    stored direction, so every save here happens on the stored picture; the
    marker must be where the piece is in the UPRIGHT photo."""
    stored = saved_at(np.rot90(PHOTO, k=1).copy(), 60)    # stored = upright turned left
    piece = np.zeros((H, W), dtype=bool)
    piece[TOP : TOP + SIZE, LEFT : LEFT + SIZE] = True
    stored_piece = np.rot90(piece, k=1)
    stored[stored_piece] = np.rot90(OTHER, k=1)[stored_piece]
    exif = Image.Exif()
    exif[0x0112] = 6                                       # "turn right to view"
    result = analyze_jpeg_ghost(save(stored, 90, exif=exif))
    assert len(result.areas) == 1
    assert on_piece(result.areas[0])


# ---------------------------------------------------------------- scoring --
def test_one_ghost_area_alone_is_suspicious_not_manipulated():
    score = score_findings(base60_fresh_piece().findings)
    assert score.verdict == Verdict.SUSPICIOUS
    assert DIFFERENT in score.reasons


def test_saved_before_note_adds_nothing():
    score = score_findings(analyze_jpeg_ghost(save(saved_at(PHOTO, 60), 90)).findings)
    assert score.verdict == Verdict.AUTHENTIC
    assert score.risk_score == 0


def test_ghost_area_agreeing_with_another_tool_is_manipulated():
    ghost = [f for f in base60_fresh_piece().findings if f.title == DIFFERENT]
    other = Finding(tool="noise", severity=Severity.MEDIUM, title="Area with unusually little grain", detail="")
    assert score_findings(ghost + [other]).verdict == Verdict.MANIPULATED


# -------------------------------------------------------------------- API --
def test_api_returns_the_jpeg_ghost_result(client):
    upload = {"file": ("ghost.jpg", save(paste(saved_at(PHOTO, 60), OTHER), 90), "image/jpeg")}
    response = client.post("/api/analyze", files=upload)
    assert response.status_code == 200
    ghost = response.json()["jpeg_ghost"]
    assert ghost["applicable"] is True
    assert ghost["earlier_quality"] == 60
    assert len(ghost["areas"]) == 1
    assert any(f["tool"] == "jpeg-ghost" and f["severity"] == "medium" for f in response.json()["findings"])


def test_api_png_gets_a_quiet_result(client):
    upload = {"file": ("photo.png", save(PHOTO[:256, :256], fmt="PNG"), "image/png")}
    ghost = client.post("/api/analyze", files=upload).json()["jpeg_ghost"]
    assert ghost["applicable"] is False and ghost["findings"] == []
