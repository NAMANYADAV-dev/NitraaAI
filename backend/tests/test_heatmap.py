"""
test_heatmap.py  -  tests for the forensic heatmap (heatmap.py).

WHAT IT CHECKS:
    1. Merging rules on hand-made grids:
         no grid at all            -> not applicable
         one ELA spot alone        -> faint, no region (ELA alone is a hint)
         ELA + noise on one spot   -> full strength, a region, 2 tools agree
         ELA + noise apart         -> no agreement anywhere
         copy-move alone           -> a region (an exact twin is near-proof)
         tools with different cell sizes still line up
         a grid covering only a centre crop is placed on that crop
         tiny speckle gives no region
    2. The overlay picture: a WebP with transparency, clear where calm.
    3. Real photos through all four tools:
         a piece pasted into a photo      -> one region on it
         a piece with its own JPEG ghost  -> tools agree on it
         the same photo, unedited     -> no region
    Run with:   uv run pytest
"""

import base64
import io

import numpy as np
from PIL import Image

from app.services.forensics.copy_move import analyze_copy_move
from app.services.forensics.ela import analyze_ela
from app.services.forensics.heatmap import AGREE_LEVEL, build_heatmap
from app.services.forensics.jpeg_ghost import analyze_jpeg_ghost
from app.services.forensics.noise import analyze_noise
from app.services.forensics.suspicion_grid import make_grid
from tests import test_jpeg_ghost as gh

SIZE = (1200, 900)   # a 4:3 photo -> 72 x 96 common grid


def spot(rows: int, cols: int, top: float, left: float, side: float, value: float = 1.0) -> np.ndarray:
    """A grid of 0s with a square of `value` at (top, left), sizes 0-1."""
    a = np.zeros((rows, cols))
    r0, c0 = int(top * rows), int(left * cols)
    a[r0 : r0 + max(1, round(side * rows)), c0 : c0 + max(1, round(side * cols))] = value
    return a


def heat_at(result, x: float, y: float) -> float:
    """Decode the overlay's opacity at a 0-1 point (0 = clear)."""
    raw = base64.b64decode(result.image.split(",", 1)[1])
    picture = Image.open(io.BytesIO(raw)).convert("RGBA")
    return picture.getpixel((int(x * (picture.width - 1)), int(y * (picture.height - 1))))[3] / 255


# ---------------------------------------------------------- merging rules --
def test_no_grids_is_not_applicable():
    result = build_heatmap({"ela": None, "noise": None}, SIZE)
    assert not result.applicable
    assert result.tools_missing == ["ela", "noise"]
    assert result.image is None and result.regions == []


def test_one_ela_spot_alone_is_faint_and_no_region():
    result = build_heatmap({"ela": make_grid(spot(24, 32, 0.2, 0.2, 0.2)), "noise": make_grid(np.zeros((24, 32)))}, SIZE)
    assert result.applicable
    assert result.regions == []                      # 1.0 x 0.4 stays below a region
    assert 0 < heat_at(result, 0.3, 0.3) < 0.5       # but still visible, faintly


def test_ela_and_noise_on_one_spot_agree():
    result = build_heatmap({
        "ela": make_grid(spot(24, 32, 0.2, 0.2, 0.2)),
        "noise": make_grid(spot(24, 32, 0.2, 0.2, 0.2)),
    }, SIZE)
    assert len(result.regions) == 1
    region = result.regions[0]
    assert region.tools == ["ela", "noise"] and region.agreeing == 2
    assert region.peak == 1.0
    assert abs(region.x - 0.3) < 0.03 and abs(region.y - 0.3) < 0.03
    assert abs(region.area_share - 0.04) < 0.01      # a 0.2 x 0.2 square


def test_ela_and_noise_apart_do_not_agree():
    result = build_heatmap({
        "ela": make_grid(spot(24, 32, 0.1, 0.1, 0.15)),
        "noise": make_grid(spot(24, 32, 0.6, 0.6, 0.15)),
    }, SIZE)
    assert all(r.agreeing == 1 for r in result.regions)
    assert all(r.tools == ["noise"] for r in result.regions)   # noise alone just reaches 0.5; ELA alone does not


def test_copy_move_alone_makes_a_region():
    result = build_heatmap({"copy-move": make_grid(spot(72, 96, 0.5, 0.5, 0.1)), "ela": make_grid(np.zeros((24, 32)))}, SIZE)
    assert len(result.regions) == 1
    assert result.regions[0].tools == ["copy-move"] and result.regions[0].peak == 1.0


def test_tools_with_different_cell_sizes_line_up():
    """ELA ~6 x 8 cells, copy-move 72 x 96 cells: the same spot still agrees."""
    result = build_heatmap({
        "ela": make_grid(spot(6, 8, 0.5, 0.5, 0.17)),
        "copy-move": make_grid(spot(72, 96, 0.5, 0.5, 0.17)),
    }, SIZE)
    assert result.regions[0].agreeing == 2


def test_a_centre_crop_grid_is_placed_on_the_crop():
    """JPEG ghost may check only a centre crop: its grid's 'top-left' square
    is the crop's top-left, not the photo's."""
    crop = spot(10, 10, 0.0, 0.0, 0.2)               # top-left 2 x 2 squares of the crop
    ghost = make_grid(crop, covered_width=0.5, covered_height=0.5, left=0.25, top=0.25)
    result = build_heatmap({"jpeg-ghost": ghost, "noise": make_grid(spot(24, 32, 0.25, 0.25, 0.1))}, SIZE)
    region = result.regions[0]
    assert region.agreeing == 2
    assert abs(region.left - 0.25) < 0.02 and abs(region.top - 0.25) < 0.02
    assert heat_at(result, 0.05, 0.05) == 0.0        # outside the crop: no opinion, clear


def test_tiny_speckle_gives_no_region():
    a = np.zeros((72, 96))
    a[10, 10] = a[40, 70] = 1.0                      # two lone cells
    result = build_heatmap({"copy-move": make_grid(a)}, SIZE)
    assert result.regions == []


def test_regions_with_agreement_come_first():
    result = build_heatmap({
        "copy-move": make_grid(spot(72, 96, 0.1, 0.1, 0.25)),     # big, alone
        "ela": make_grid(spot(24, 32, 0.7, 0.7, 0.1)),            # small, but ...
        "noise": make_grid(spot(24, 32, 0.7, 0.7, 0.1)),          # ... two tools agree
    }, SIZE)
    assert [r.agreeing for r in result.regions] == [2, 1]


# --------------------------------------------------------------- overlay --
def test_overlay_is_a_transparent_webp_shaped_like_the_photo():
    result = build_heatmap({"ela": make_grid(spot(24, 32, 0.2, 0.2, 0.2)), "noise": make_grid(spot(24, 32, 0.2, 0.2, 0.2))}, SIZE)
    assert result.image.startswith("data:image/webp;base64,")
    raw = base64.b64decode(result.image.split(",", 1)[1])
    picture = Image.open(io.BytesIO(raw))
    assert picture.mode == "RGBA"
    assert abs(picture.width / picture.height - 4 / 3) < 0.02
    assert heat_at(result, 0.9, 0.9) == 0.0          # calm: fully clear
    assert heat_at(result, 0.3, 0.3) > 0.7           # agreed spot: strong


# ----------------------------------------------------------- real photos --
def _all_grids(data: bytes) -> dict:
    return {
        "ela": analyze_ela(data).grid,
        "noise": analyze_noise(data).grid,
        "copy-move": analyze_copy_move(data).grid,
        "jpeg-ghost": analyze_jpeg_ghost(data).grid,
    }


def test_pasted_piece_is_found_where_it_is():
    """Photo saved at 60, a piece of another picture pasted in, saved at 90.
    Only JPEG ghost sees it (ELA stays under its own hotspot rule), so it is
    one region from one tool, at JPEG ghost's lone weight."""
    data = gh.save(gh.paste(gh.saved_at(gh.PHOTO, 60), gh.OTHER), 90)
    result = build_heatmap(_all_grids(data), (gh.W, gh.H))
    assert result.tools_used == ["copy-move", "ela", "jpeg-ghost", "noise"]
    assert len(result.regions) == 1
    region = result.regions[0]
    assert region.tools == ["jpeg-ghost"] and region.peak == 0.7
    assert abs(region.x - (gh.LEFT + gh.SIZE / 2) / gh.W) < 0.03
    assert abs(region.y - (gh.TOP + gh.SIZE / 2) / gh.H) < 0.03


def test_piece_with_its_own_ghost_has_tools_agreeing():
    """A piece of a JPEG saved at 60 pasted into a fresh photo: JPEG ghost
    and noise both point at it, so it shows at full strength."""
    data = gh.save(gh.paste(gh.PHOTO, gh.saved_at(gh.OTHER, 60)), 90)
    result = build_heatmap(_all_grids(data), (gh.W, gh.H))
    top = result.regions[0]
    assert top.agreeing >= 2 and {"jpeg-ghost", "noise"} <= set(top.tools)
    assert top.peak == 1.0
    assert abs(top.x - (gh.LEFT + gh.SIZE / 2) / gh.W) < 0.05
    assert abs(top.y - (gh.TOP + gh.SIZE / 2) / gh.H) < 0.05


def test_unedited_photo_has_no_region():
    data = gh.save(gh.saved_at(gh.PHOTO, 60), 90)    # same history everywhere
    result = build_heatmap(_all_grids(data), (gh.W, gh.H))
    assert result.applicable
    assert result.regions == []
    assert result.hot_share == 0.0


def test_scores_below_agree_level_never_count_as_agreement():
    weak = make_grid(spot(24, 32, 0.4, 0.4, 0.2, value=AGREE_LEVEL - 0.01))
    result = build_heatmap({"ela": weak, "noise": weak}, SIZE)
    assert result.regions == []


# -------------------------------------------------------------------- API --
def test_api_returns_the_heatmap_and_the_boost(client):
    """/api/analyze returns the heatmap, and the boost shows in the score
    breakdown when two tools with findings agree on one spot."""
    data = gh.save(gh.paste(gh.PHOTO, gh.saved_at(gh.OTHER, 60)), 90)
    body = client.post("/api/analyze", files={"file": ("pasted.jpg", data, "image/jpeg")}).json()
    heatmap = body["heatmap"]
    assert heatmap["applicable"] is True
    assert heatmap["tools_used"] == ["copy-move", "ela", "jpeg-ghost", "noise"]
    assert heatmap["image"].startswith("data:image/webp;base64,")
    assert heatmap["regions"][0]["agreeing"] >= 2
    breakdown = body["score_breakdown"]
    assert breakdown["region_boost"] > 0
    assert "point at the same area" in breakdown["region_boost_note"]
    # The tools' own grids stay server-only.
    assert "grid" not in body["ela"] and "grid" not in body["jpeg_ghost"]


def test_api_png_has_a_heatmap_without_jpeg_ghost(client):
    data = gh.save(gh.PHOTO, fmt="PNG")
    body = client.post("/api/analyze", files={"file": ("clean.png", data, "image/png")}).json()
    heatmap = body["heatmap"]
    assert "jpeg-ghost" in heatmap["tools_missing"]   # no JPEG history in a PNG
    assert heatmap["regions"] == []
    assert body["score_breakdown"]["region_boost"] == 0.0
