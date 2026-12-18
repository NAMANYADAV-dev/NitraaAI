"""
heatmap.py  -  Phase 7, step 2: the forensic heatmap.

WHAT IT DOES:
    `build_heatmap(grids, size)` lays the suspicion grids of four tools on
    top of each other (ELA, noise, copy-move, JPEG ghost; see
    suspicion_grid.py) and returns a HeatmapResult with:
        - one "suspicious areas" overlay picture (transparent where calm,
          yellow -> red where suspicious) for the viewer's opacity slider
        - up to 5 REGIONS: where the overlay is strong, how big, and WHICH
          tools point there (the score combiner uses this later for its
          "same-region boost")
    It makes no findings of its own: every tool already reported what it
    found, and counting it again here would count it twice.

WHY AGREEMENT MATTERS:
    Each tool has its own false alarms: ELA lights up sharp edges and text,
    noise lights up naturally smooth objects (car paint, a screen), JPEG
    ghost lights up flat-ish areas by chance. But those false alarms happen
    in DIFFERENT places for different tools, because the tools measure
    different things. A pasted object fools them all at once, in the SAME
    place. So two or more tools agreeing on one spot is much stronger
    evidence than one tool alone.

HOW IT WORKS:
    1. A common grid: COMMON_LONG cells along the photo's long side
       (96 -> about 1 % of the side per cell), square cells.
    2. Every tool's grid is sampled at the centre of each common cell,
       using its left / top / covered_* position, so tools with different
       cell sizes (ELA ~24 across, copy-move 80) line up. Outside a tool's
       grid (e.g. JPEG ghost checked only a centre crop) it has no opinion
       there: 0.
    3. Agreement per cell: how many tools are at least AGREE_LEVEL (0.5)
       within one common cell of it (a small "reach", because the tools'
       cells never line up exactly).
    4. The heatmap value per cell:
         - 2+ tools agree: the strongest tool's score, in full;
         - otherwise: each tool's score times its LONE weight, the
           strongest of those. The lone weights follow each tool's own
           finding severity: ELA hotspots are LOW (0.4), noise LOW or
           MEDIUM (0.5), JPEG ghost MEDIUM (0.7), copy-move HIGH (1.0, an
           exact twin is near-proof on its own).
       So a lone ELA edge shows as a faint yellow, while ELA + noise on the
       same spot shows as red.
    5. Regions: touching cells of at least REGION_LEVEL (0.5) are joined
       (flood fill); tiny ones (fewer than MIN_REGION_CELLS) are dropped.
       Strongest agreement first, then biggest and hottest.

WEIGHTS:
    TOOL_WEIGHTS are all 1.0 for now, like the score engine's section
    weights: tuned later on labelled images, never by hand.

NOT HERE (later steps):
    The combiner's same-region boost (step 3), the API field (step 4) and
    the viewer overlay (step 5).
"""

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from app.core.data_url import MAP_MAX_SIDE, webp_data_url
from app.services.forensics.noise import _group_areas
from app.services.forensics.suspicion_grid import SuspicionGrid

COMMON_LONG = 96       # common grid cells along the photo's long side
AGREE_LEVEL = 0.5      # a tool "points here" from this score
AGREE_REACH = 1        # ... within this many common cells (tools' cells never line up exactly)
MIN_AGREEING = 2       # this many tools pointing at one spot = agreement
REGION_LEVEL = 0.5     # heatmap cells from this value form regions
MIN_REGION_CELLS = 4   # smaller regions are speckle (4 cells ~ 0.04 % of the photo)
MAX_REGIONS = 5
MAX_ALPHA = 0.85       # the hottest cell's opacity in the overlay picture

# How much a tool counts ALONE (no other tool agrees), from its own
# finding severity: LOW 0.4, LOW/MEDIUM 0.5, MEDIUM 0.7, HIGH 1.0.
LONE_WEIGHT = {"ela": 0.4, "noise": 0.5, "jpeg-ghost": 0.7, "copy-move": 1.0}
DEFAULT_LONE_WEIGHT = 0.4          # a tool added later without its own entry
# Per-tool weight before anything else: all 1.0 until tuned on labelled images.
TOOL_WEIGHTS: dict[str, float] = {}
DEFAULT_TOOL_WEIGHT = 1.0


class HeatmapRegion(BaseModel):
    """One suspicious area. Positions and sizes are 0-1 of the upright photo."""

    x: float              # centre
    y: float
    left: float           # bounding box
    top: float
    width: float
    height: float
    area_share: float     # share of the photo it covers
    peak: float           # hottest heatmap value inside (0-1)
    tools: list[str]      # tools pointing at it (score >= AGREE_LEVEL in or right next to it)
    agreeing: int         # len(tools): 2+ means the tools agree on this spot


class HeatmapResult(BaseModel):
    """The merged "suspicious areas" map."""

    applicable: bool = False            # False when no tool gave a grid
    tools_used: list[str] = Field(default_factory=list)     # tools that gave a grid
    tools_missing: list[str] = Field(default_factory=list)  # tools that could not judge
    rows: int | None = None             # common grid size
    cols: int | None = None
    hot_share: float | None = None      # share of the photo at REGION_LEVEL or above
    regions: list[HeatmapRegion] = Field(default_factory=list)
    # Overlay, "data:image/webp;base64,..." with transparency: lay it over the photo.
    image: str | None = None


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _common_shape(width: int, height: int) -> tuple[int, int]:
    """Step 1: (rows, cols) with COMMON_LONG cells on the long side."""
    if width >= height:
        return max(1, round(COMMON_LONG * height / width)), COMMON_LONG
    return COMMON_LONG, max(1, round(COMMON_LONG * width / height))


def _sample(grid: SuspicionGrid, rows: int, cols: int) -> np.ndarray:
    """Step 2: the tool's score at the centre of every common cell (0
    where the tool's grid does not reach)."""
    values = grid.as_array()
    ys = (np.arange(rows) + 0.5) / rows
    xs = (np.arange(cols) + 0.5) / cols
    fy = (ys - grid.top) / grid.covered_height       # 0-1 inside the tool's grid
    fx = (xs - grid.left) / grid.covered_width
    inside_y, inside_x = (fy >= 0) & (fy < 1), (fx >= 0) & (fx < 1)
    r = np.clip((fy * grid.rows).astype(int), 0, grid.rows - 1)
    c = np.clip((fx * grid.cols).astype(int), 0, grid.cols - 1)
    sampled = values[np.ix_(r, c)]
    return np.where(inside_y[:, None] & inside_x[None, :], sampled, 0.0)


def _reach(mask: np.ndarray, steps: int) -> np.ndarray:
    """Grow a True/False map by `steps` cells in every direction (8 neighbours)."""
    out = mask.copy()
    for _ in range(steps):
        p = np.pad(out, 1)
        h, w = out.shape
        out = np.logical_or.reduce([p[dy : dy + h, dx : dx + w] for dy in range(3) for dx in range(3)])
    return out


def _overlay(heat: np.ndarray, width: int, height: int) -> str:
    """Transparent where calm, yellow (faint) to red (strong), smoothed up
    to the photo's shape (at most MAP_MAX_SIDE)."""
    yellow, red = np.array([255, 205, 40.0]), np.array([225, 30, 30.0])
    rgb = yellow + (red - yellow) * heat[..., None]
    alpha = (heat * MAX_ALPHA * 255)[..., None]
    rgba = np.concatenate([rgb, alpha], axis=2).round().astype(np.uint8)
    scale = MAP_MAX_SIDE / max(width, height)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    picture = Image.fromarray(rgba, "RGBA").resize(size, Image.Resampling.BILINEAR)
    return webp_data_url(picture)


# ---------------------------------------------------------------------------
# The heatmap
# ---------------------------------------------------------------------------
def build_heatmap(grids: dict[str, SuspicionGrid | None], size: tuple[int, int]) -> HeatmapResult:
    """Merge the tools' suspicion grids. `grids`: tool name -> its grid (None
    when the tool could not judge). `size`: the upright photo's (width,
    height) in pixels; only its shape matters."""
    result = HeatmapResult()
    width, height = size
    usable = {name: g for name, g in grids.items() if g is not None}
    result.tools_used = sorted(usable)
    result.tools_missing = sorted(name for name, g in grids.items() if g is None)
    if not usable or width <= 0 or height <= 0:
        return result

    rows, cols = _common_shape(width, height)
    result.applicable = True
    result.rows, result.cols = rows, cols

    names = sorted(usable)
    scores = np.stack([
        np.clip(_sample(usable[n], rows, cols) * TOOL_WEIGHTS.get(n, DEFAULT_TOOL_WEIGHT), 0, 1) for n in names
    ])                                                            # (tools, rows, cols)
    pointing = np.stack([_reach(s >= AGREE_LEVEL, AGREE_REACH) for s in scores])
    agreeing = pointing.sum(axis=0)

    # Step 4: full strength where tools agree, lone weights elsewhere.
    lone = np.array([LONE_WEIGHT.get(n, DEFAULT_LONE_WEIGHT) for n in names])[:, None, None]
    heat = np.where(agreeing >= MIN_AGREEING, scores.max(axis=0), (scores * lone).max(axis=0))
    result.hot_share = round(float((heat >= REGION_LEVEL).mean()), 4)

    # Step 5: regions.
    regions = []
    for cells in _group_areas(heat >= REGION_LEVEL):
        if len(cells) < MIN_REGION_CELLS:
            continue
        r = np.array([p[0] for p in cells])
        c = np.array([p[1] for p in cells])
        # Same "pointing" (with reach) as the agreement count, so the list
        # and the agreement always match.
        tools = [n for i, n in enumerate(names) if pointing[i, r, c].any()]
        weights = heat[r, c]
        regions.append(HeatmapRegion(
            x=round(float((np.average(c, weights=weights) + 0.5) / cols), 4),
            y=round(float((np.average(r, weights=weights) + 0.5) / rows), 4),
            left=round(float(c.min() / cols), 4),
            top=round(float(r.min() / rows), 4),
            width=round(float((c.max() - c.min() + 1) / cols), 4),
            height=round(float((r.max() - r.min() + 1) / rows), 4),
            area_share=round(len(cells) / (rows * cols), 4),
            peak=round(float(weights.max()), 3),
            tools=tools,
            agreeing=len(tools),
        ))
    regions.sort(key=lambda g: (g.agreeing, g.peak * g.area_share), reverse=True)
    result.regions = regions[:MAX_REGIONS]

    result.image = _overlay(heat, width, height)
    return result
