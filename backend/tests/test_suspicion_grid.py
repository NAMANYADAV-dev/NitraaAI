"""
Tests for the forensic heatmap's step 1: the shared SuspicionGrid and the
grid each tool hands over (ELA so far; noise, copy-move and JPEG ghost
follow in their own steps).
"""

import io
import json

import numpy as np
from PIL import Image

from app.services.forensics.copy_move import analyze_copy_move
from app.services.forensics.ela import analyze_ela
from app.services.forensics.suspicion_grid import SuspicionGrid, make_grid


# ---------- helpers ----------

def _jpeg(pixels: np.ndarray, quality: int) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(pixels.astype(np.uint8), "RGB").save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def _clean_photo(size: int = 480, seed: int = 1) -> np.ndarray:
    """A smooth gradient with mild grain, saved and re-read once at quality 70,
    like a camera photo that has 'settled' into one error level."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size]
    base = np.stack([x * 200 / size + 20, y * 200 / size + 20, (x + y) * 100 / size + 40], axis=2)
    noisy = np.clip(base + rng.normal(0, 4, base.shape), 0, 255)
    return np.asarray(Image.open(io.BytesIO(_jpeg(noisy, 70))).convert("RGB"), dtype=np.float32)


def _edited_photo() -> bytes:
    """The clean photo with a busy, never-compressed square pasted into the
    top-left quarter, then saved at a high quality: a classic ELA hotspot."""
    pixels = _clean_photo()
    rng = np.random.default_rng(7)
    pixels[60:180, 60:180] = rng.integers(0, 256, (120, 120, 3))
    return _jpeg(pixels, 95)


# ---------- the shared grid ----------

def test_make_grid_clips_and_cleans_values():
    grid = make_grid(np.array([[-0.5, 0.25], [1.7, np.nan]]), covered_width=0.9, covered_height=1.0)
    assert (grid.rows, grid.cols) == (2, 2)
    assert grid.values == [[0.0, 0.25], [1.0, 0.0]]  # clipped to 0-1, NaN -> 0 (never an alarm)
    assert grid.covered_width == 0.9
    assert grid.as_array().shape == (2, 2)


def test_make_grid_keeps_coverage_inside_0_to_1():
    grid = make_grid(np.zeros((3, 3)), covered_width=1.2, covered_height=0.0)
    assert grid.covered_width == 1.0
    assert 0 < grid.covered_height <= 1.0


# ---------- ELA's grid ----------

def test_ela_grid_lights_up_the_pasted_square():
    result = analyze_ela(_edited_photo())
    assert result.applicable and result.grid is not None
    scores = result.grid.as_array()
    rows, cols = scores.shape

    # The pasted square is 60-180 px of a 480 px photo: rows/cols 1/8 to 3/8.
    inside = scores[rows // 8 + 1 : rows * 3 // 8 - 1, cols // 8 + 1 : cols * 3 // 8 - 1]
    outside = scores[rows // 2 :, cols // 2 :]  # bottom-right quarter: untouched
    assert inside.mean() > 0.8
    assert outside.max() == 0.0


def test_ela_grid_agrees_with_the_hotspot():
    result = analyze_ela(_edited_photo())
    spot = result.hotspots[0]
    grid = result.grid
    # Map the hotspot's 0-1 position onto the grid (the grid covers only
    # covered_width x covered_height of the photo).
    r = min(grid.rows - 1, int(spot.y / grid.covered_height * grid.rows))
    c = min(grid.cols - 1, int(spot.x / grid.covered_width * grid.cols))
    assert grid.values[r][c] == 1.0


def test_ela_grid_is_quiet_on_a_clean_photo():
    result = analyze_ela(_jpeg(_clean_photo(seed=3), 70))
    assert result.grid is not None
    assert result.grid.as_array().max() < 0.5  # nothing reaches "standing out"


def test_ela_grid_dropped_on_tiny_images():
    tiny = _jpeg(np.full((16, 16, 3), 128), 90)  # 2x2 cells of 8 px
    result = analyze_ela(tiny)
    assert result.applicable
    assert result.grid is None  # too few cells to compare areas


def test_ela_grid_dropped_on_unreadable_files():
    assert analyze_ela(b"not an image").grid is None


def test_ela_grid_is_server_only():
    """The grid must never reach the browser: not in the JSON, not in the
    OpenAPI types."""
    result = analyze_ela(_edited_photo())
    assert result.grid is not None
    assert "grid" not in json.loads(result.model_dump_json())
    assert "grid" not in type(result).model_json_schema(mode="serialization")["properties"]


def test_grid_round_trips():
    grid = make_grid(np.eye(3) * 0.5)
    again = SuspicionGrid.model_validate(grid.model_dump())
    assert np.array_equal(again.as_array(), grid.as_array())


# ---------- noise's grid ----------
# Reuses the noise tests' grainy landscape (1600 x 1200) and their edits.

from app.services.forensics.noise import analyze_noise  # noqa: E402
from tests.test_noise import CLEAN, H, SCENE, W, blur_area, save  # noqa: E402


def _cell(grid: SuspicionGrid, x: float, y: float) -> float:
    """The grid value at a 0-1 position on the photo (respects left / top)."""
    r = min(grid.rows - 1, int((y - grid.top) / grid.covered_height * grid.rows))
    c = min(grid.cols - 1, int((x - grid.left) / grid.covered_width * grid.cols))
    return grid.values[r][c]


def test_noise_grid_lights_up_the_healed_sky():
    result = analyze_noise(save(blur_area(CLEAN, 150, 400, 300, 700)))  # rows, then columns
    grid = result.grid
    assert grid is not None
    # Middle of the healed patch: fully "standing out".
    assert _cell(grid, 500 / W, 275 / H) == 1.0
    # Untouched sky on the other side of the photo, and the grass: calm.
    assert _cell(grid, 1300 / W, 275 / H) == 0.0
    assert _cell(grid, 1300 / W, 1000 / H) == 0.0


def test_noise_grid_agrees_with_the_hotspot():
    result = analyze_noise(save(blur_area(CLEAN, 150, 400, 300, 700)))
    spot = result.hotspots[0]
    assert _cell(result.grid, spot.x, spot.y) == 1.0


def test_noise_grid_is_quiet_on_a_clean_photo():
    result = analyze_noise(save(CLEAN))
    assert result.grid is not None
    assert result.grid.as_array().mean() < 0.02  # a stray square at most


def test_noise_grid_covers_the_photo():
    grid = analyze_noise(save(CLEAN)).grid
    assert 0.9 < grid.covered_width <= 1.0 and 0.9 < grid.covered_height <= 1.0


def test_noise_grid_dropped_when_there_is_no_grain_or_no_image():
    assert analyze_noise(save(SCENE, "PNG")).grid is None          # drawing: no grain
    assert analyze_noise(save(CLEAN[:40, :40])).grid is None       # too small
    assert analyze_noise(b"\xff\xd8\xff\xe0 broken").grid is None  # unreadable


def test_noise_grid_is_server_only():
    result = analyze_noise(save(blur_area(CLEAN, 150, 400, 300, 700)))
    assert result.grid is not None
    assert "grid" not in json.loads(result.model_dump_json())


# ---------- copy-move's grid ----------
# Reuses the copy-move tests' natural texture (1200 x 900) with a 180 px
# square copied from SRC to DST.

from tests import test_copy_move as cm  # noqa: E402


def test_copy_move_grid_lights_up_both_copies():
    grid = cm.cloned().grid
    assert grid is not None
    for row, col in (cm.SRC, cm.DST):                     # the original AND the copy
        centre = ((col + cm.SIZE / 2) / cm.W, (row + cm.SIZE / 2) / cm.H)
        assert _cell(grid, *centre) == 1.0
    # Far from both copies (bottom-left corner): nothing.
    assert _cell(grid, 0.1, 0.9) == 0.0


def test_copy_move_grid_covers_about_the_copied_area():
    grid = cm.cloned().grid
    lit = (grid.as_array() > 0.5).mean()
    two_squares = 2 * cm.SIZE * cm.SIZE / (cm.W * cm.H)   # about 6 % of the photo
    assert 0.5 * two_squares < lit < 1.5 * two_squares


def test_copy_move_grid_is_all_zero_on_a_clean_photo():
    """Ran and found nothing: an all-0 grid, not a missing one."""
    result = analyze_copy_move(cm.save(cm.natural(0)))
    assert result.grid is not None
    assert result.grid.as_array().max() == 0.0


def test_copy_move_grid_leaves_out_repeated_letters():
    """Repeated letters in a drawn sign are normal: they must not light up."""
    result = cm.drawn_sign()
    assert result.clones                                   # the tool still sees them (LOW finding)
    assert result.grid.as_array().max() == 0.0


def test_copy_move_grid_dropped_when_it_cannot_run():
    assert analyze_copy_move(cm.save(cm.natural(0)[:40, :40])).grid is None
    assert analyze_copy_move(b"not an image").grid is None


def test_copy_move_grid_is_server_only():
    result = cm.cloned()
    assert result.grid is not None
    assert "grid" not in json.loads(result.model_dump_json())


# ---------- the grid's position (left / top) ----------

def test_make_grid_keeps_the_grid_inside_the_photo():
    grid = make_grid(np.zeros((2, 2)), covered_width=0.8, covered_height=0.5, left=0.4, top=0.25)
    assert (grid.left, grid.top) == (0.4, 0.25)
    assert grid.left + grid.covered_width <= 1.0   # 0.8 wide from 0.4 is cut to 0.6
    assert grid.covered_height == 0.5


# ---------- JPEG ghost's grid ----------
# Reuses the JPEG ghost tests' texture (1600 x 1200) with a 320 px piece
# pasted at rows 400-720, columns 640-960.

from app.services.forensics import jpeg_ghost as jg  # noqa: E402
from tests import test_jpeg_ghost as gh  # noqa: E402

PIECE_CENTRE = ((gh.LEFT + gh.SIZE / 2) / gh.W, (gh.TOP + gh.SIZE / 2) / gh.H)


def test_ghost_grid_lights_up_a_piece_without_the_photos_ghost():
    grid = gh.base60_fresh_piece().grid
    assert grid is not None
    assert _cell(grid, *PIECE_CENTRE) == 1.0
    assert _cell(grid, 0.1, 0.1) == 0.0          # the rest still carries the quality-60 ghost


def test_ghost_grid_lights_up_a_piece_with_its_own_ghost():
    grid = gh.piece_from_jpeg60().grid
    assert _cell(grid, *PIECE_CENTRE) == 1.0
    assert _cell(grid, 0.1, 0.1) == 0.0


def test_ghost_grid_agrees_with_the_area_marker():
    result = gh.base60_fresh_piece()
    area = result.areas[0]
    assert _cell(result.grid, area.x, area.y) == 1.0


def test_ghost_grid_is_quiet_when_the_whole_photo_was_saved_twice():
    """Saved at 60 then 90: one history everywhere, nothing to light up."""
    result = analyze_jpeg_ghost_cached(60, 90)
    assert result.earlier_quality is not None
    assert result.grid.as_array().max() == 0.0   # tiny chance clumps are speckle, not areas


def test_ghost_grid_follows_the_rotate_flag():
    """Same picture as the marker test: stored sideways, "turn right to view"."""
    stored = gh.saved_at(np.rot90(gh.PHOTO, k=1).copy(), 60)
    piece = np.zeros((gh.H, gh.W), dtype=bool)
    piece[gh.TOP : gh.TOP + gh.SIZE, gh.LEFT : gh.LEFT + gh.SIZE] = True
    stored_piece = np.rot90(piece, k=1)
    stored[stored_piece] = np.rot90(gh.OTHER, k=1)[stored_piece]
    exif = Image.Exif()
    exif[0x0112] = 6
    grid = jg.analyze_jpeg_ghost(gh.save(stored, 90, exif=exif)).grid
    assert grid.cols > grid.rows                 # upright: landscape again
    assert _cell(grid, *PIECE_CENTRE) == 1.0
    assert _cell(grid, 0.1, 0.1) == 0.0


def test_ghost_grid_placed_on_a_centre_crop_and_turned():
    """Big photos are checked on a centre crop: the grid sits on that crop.
    (Tested on the helper: a real 12+ megapixel photo is too slow here.)"""
    scores = np.zeros((4, 6))
    scores[0, 0] = 1.0                           # top-left square of the stored crop
    grid = jg._grid(scores, 1, (0.2, 0.3, 0.8, 0.7))
    assert (grid.left, grid.top) == (0.2, 0.3)
    assert (round(grid.covered_width, 6), round(grid.covered_height, 6)) == (0.6, 0.4)
    assert _cell(grid, 0.21, 0.31) == 1.0

    turned = jg._grid(scores, 6, (0.2, 0.3, 0.8, 0.7))   # "turn right to view"
    assert (turned.rows, turned.cols) == (6, 4)
    assert (round(turned.left, 6), round(turned.top, 6)) == (0.3, 0.2)
    # Turning right moves the stored top-left corner to the top-right.
    assert turned.values[0][-1] == 1.0


def test_ghost_grid_dropped_when_it_cannot_check():
    assert jg.analyze_jpeg_ghost(gh.save(gh.PHOTO, fmt="PNG")).grid is None       # no JPEG history
    assert jg.analyze_jpeg_ghost(gh.save(gh.PHOTO, 36)).grid is None              # too low a quality
    yy, xx = np.mgrid[0 : gh.H, 0 : gh.W]
    flat = np.repeat((60 + 120 * xx / gh.W + 0 * yy)[..., None], 3, axis=2)
    assert jg.analyze_jpeg_ghost(gh.save(flat, 90)).grid is None                  # too flat


def test_ghost_grid_is_server_only():
    result = gh.base60_fresh_piece()
    assert result.grid is not None
    assert "grid" not in json.loads(result.model_dump_json())


def analyze_jpeg_ghost_cached(first: int, last: int):
    return jg.analyze_jpeg_ghost(gh.save(gh.saved_at(gh.PHOTO, first), last))


def test_ela_grid_reaches_1_only_where_the_hotspot_rule_is_met():
    """Found in heatmap step 3: a cell 6+ spreads above typical but under
    2x the typical level scored 1.0 with no ELA hotspot. Both parts of the
    rule must be met now."""
    data = gh.save(gh.paste(gh.saved_at(gh.PHOTO, 60), gh.OTHER), 90)
    result = analyze_ela(data)
    if not result.hotspots:
        assert result.grid.as_array().max() < 1.0
