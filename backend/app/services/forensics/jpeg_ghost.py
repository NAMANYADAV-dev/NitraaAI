"""
jpeg_ghost.py  -  Phase 3 tool: JPEG ghosts (parts saved at a different
quality before the last save).

WHAT IT DOES:
    `analyze_jpeg_ghost(data)` returns a JpegGhostResult with:
        - whether the whole photo was saved as a JPEG before, and at about
          which quality (common and innocent: apps and chats re-save photos)
        - up to 3 AREAS whose history differs from the rest of the photo,
          each with a marker position (x, y from 0 to 1)
        - a "ghost map" picture for the website slider
        - Findings (MEDIUM for an area, INFO for the whole-photo note)

THE IDEA (Hany Farid, "Exposing digital forgeries from JPEG ghosts", 2009):
    Saving a JPEG at quality q rounds every 8 x 8 block to fit q. Saving it
    AGAIN at the same q changes almost nothing: the block already fits.
    Now say a photo was saved at 60, and later the whole thing was saved at
    90. Re-save it at many qualities and measure how much each part
    changes: going from 40 up to 90 the change shrinks, EXCEPT for a dip at
    60, where the old rounding fits again. That dip is the "ghost" of the
    earlier save.

    Every part of an honest photo has the same history, so it has the same
    ghost (or none). A piece pasted in from another picture has a DIFFERENT
    history:
        - the rest of the photo shows a ghost at 60, the pasted piece not
          (it was never saved at 60), or
        - the pasted piece carries its own ghost (it came from a JPEG saved
          at 60) that the rest of the photo does not have.
    Either way the piece stands out. That is the evidence.

HOW IT WORKS:
    1. JPEGs only (other formats have no JPEG history to read). The photo
       is read in grey, as stored: no turning, so the 8 x 8 grid stays put.
    2. It is re-saved at qualities 30, 32, 34 ... up to a little below the
       quality it was last saved at (from jpeg_quality.py). A ghost above
       the last quality cannot be seen: that save rounded it away.
    3. For every 16 x 16 square, the change at each quality is measured
       (squared difference), and smoothed with its neighbours.
    4. A square has a ghost at quality q when its change at q is clearly
       lower than 4 below AND 4 above (a dip). Looking 4 away, not 2, keeps
       a dip that falls between two tested qualities (an earlier save at 51
       dips at both 50 and 52).
       Flat squares (sky, walls) are skipped: they barely change at all.
    5. Most squares with the same ghost -> the photo was saved before at
       about that quality. Then squares that clearly do NOT have it, in one
       solid area, are suspicious. Otherwise, a solid area of squares that
       DO have a ghost is suspicious.

HONEST LIMITS (also told to the user):
    - Only works when the earlier save was at a LOWER quality than the last
      one. A photo saved at 90 and then at 60 keeps no ghost.
    - A pasted piece is only seen if it sits on the same 8 x 8 grid as when
      it was first saved. Pieces moved by a few pixels lose their ghost.
    - Very small areas (under about 1 % of the photo) are not reported.

SUSPICION GRID (Phase 7, forensic heatmap):
    The result also keeps a 0-1 grid (`grid`) of the 16 x 16 squares for
    the heatmap, using the same two cases as step 5:
        - the photo has one common ghost: a square scores 0 while its dip
          at that quality is still clear (GHOST_DIP, 20 %), and climbs to 1
          as the dip fades to NO_GHOST_DIP (5 %), where it is "clearly
          missing" (the area rule);
        - no common ghost: a square scores 0 up to a 5 % dip at any quality
          and climbs to 1 at a real ghost (20 %).
    Flat squares stay 0 (they carry no readable ghost). Only squares that
    belong to a REAL area keep their score: a flagged group that passes the
    area rule (MIN_AREA_SHARE to MAX_AREA_SHARE), plus the raised squares
    (score above 0) touching it, so its soft edge shows. Everything else
    stays 0, just as it gives no finding: tiny clumps are speckle (a photo
    saved twice shows a few dozen by chance), huge ones are "the photo".
    The grid is turned upright like the markers, and when only a centre
    crop was checked, `left` / `top` / `covered_*` place it on that crop.
    No grid for non-JPEGs, too-low last quality or too-flat photos.
    Server-only: not sent to the browser.
"""

import io

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from app.core.data_url import MAP_MAX_SIDE, webp_data_url
from app.schemas.finding import Finding, Severity
from app.services.forensics.jpeg_quality import analyze_jpeg_quality
from app.services.forensics.noise import _group_areas
from app.services.forensics.suspicion_grid import SuspicionGrid, make_grid

TOOL = "jpeg-ghost"

MAX_ANALYSIS_PIXELS = 12_000_000  # bigger photos: a centre crop (kept on the 8 x 8 grid)
SQUARE = 16                       # pixels per side of one measured square (2 x 2 JPEG blocks)
LOWEST_QUALITY = 30               # re-save from this quality ...
QUALITY_STEP = 2                  # ... in steps of 2 ...
DIP_REACH = 2                     # a dip is compared with the qualities 2 steps (4 quality) away
GAP_BELOW_LAST = 4                # ... up to this far below the last save's quality
MIN_QUALITIES = 6                 # fewer re-save qualities than this: nothing to compare
MIN_DETAIL = 3.0                  # flatter squares (std of grey) are skipped
GHOST_DIP = 0.20                  # a dip at least this deep (20 % below both neighbours) is a ghost
NO_GHOST_DIP = 0.05               # a dip this shallow at the common ghost's quality: clearly none
MAJORITY = 0.5                    # this share of squares with one ghost: whole photo saved before
MIN_AREA_SHARE = 0.01             # an area must cover at least 1 % of the photo ...
MAX_AREA_SHARE = 0.40             # ... and at most 40 % (more is "the photo", not "an area")
MAX_AREAS = 3
PREVIEW_MAX_SIDE = MAP_MAX_SIDE

# EXIF orientation -> how to turn the stored picture upright (same table
# Pillow's ImageOps.exif_transpose uses).
ORIENTATION = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


class GhostArea(BaseModel):
    """An area whose JPEG history differs from the rest. Positions are 0-1."""

    x: float
    y: float
    area_share: float
    # The quality of the ghost this area HAS (it was saved at about that
    # quality before), or None when it is the area that LACKS the photo's ghost.
    ghost_quality: int | None


class JpegGhostResult(BaseModel):
    """What the JPEG ghost check found."""

    applicable: bool = False
    last_quality: int | None = None           # quality of the last save (from the tables)
    qualities_tested: list[int] = Field(default_factory=list)
    cropped: bool = False                     # very big photo: only a centre crop was checked
    # The whole photo carries a ghost: it was saved before at about this quality.
    earlier_quality: int | None = None
    ghost_share: float | None = None          # share of detailed squares with that ghost
    areas: list[GhostArea] = Field(default_factory=list)
    # Ghost map at the deciding quality, "data:image/webp;base64,...":
    # dark = changes little at that quality = carries its ghost.
    image: str | None = None
    map_quality: int | None = None
    findings: list[Finding] = Field(default_factory=list)
    # Square-by-square 0-1 map for the forensic heatmap. Server-only (exclude=True):
    # not in the API response, the OpenAPI types or the JSON report.
    grid: SuspicionGrid | None = Field(default=None, exclude=True)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _resave(grey: Image.Image, quality: int) -> np.ndarray:
    buffer = io.BytesIO()
    grey.save(buffer, "JPEG", quality=quality)
    buffer.seek(0)
    return np.asarray(Image.open(buffer), dtype=np.float32)


def _square_mean(a: np.ndarray) -> np.ndarray:
    """Mean of every SQUARE x SQUARE square (image size is a multiple of SQUARE)."""
    h, w = a.shape
    return a.reshape(h // SQUARE, SQUARE, w // SQUARE, SQUARE).mean(axis=(1, 3))


def _smooth3(a: np.ndarray) -> np.ndarray:
    """Average every square with its 8 neighbours (last two axes)."""
    p = np.pad(a, [(0, 0)] * (a.ndim - 2) + [(1, 1), (1, 1)], mode="edge")
    h, w = a.shape[-2:]
    return sum(p[..., dy : dy + h, dx : dx + w] for dy in range(3) for dx in range(3)) / 9


def _dips(change: np.ndarray) -> np.ndarray:
    """How deep each quality's dip is, per square: 1 - change / the lower of
    the changes DIP_REACH qualities below and above. 0 near the ends."""
    k = DIP_REACH
    depth = np.zeros_like(change)
    neighbours = np.minimum(change[: -2 * k], change[2 * k :])
    depth[k:-k] = 1 - change[k:-k] / np.maximum(neighbours, 1e-6)
    return depth


def _upright(mask: np.ndarray, orientation: int) -> np.ndarray:
    """Turn a stored-orientation array the way the browser shows the photo."""
    if orientation not in ORIENTATION:
        return mask
    picture = Image.fromarray(mask).transpose(ORIENTATION[orientation])
    return np.asarray(picture)


def _upright_scores(scores: np.ndarray, orientation: int) -> np.ndarray:
    """Turn a stored-orientation score array upright (same turns as
    ORIENTATION, done in NumPy so 0-1 decimals stay exact)."""
    turns = {
        2: np.fliplr,
        3: lambda a: np.rot90(a, 2),
        4: np.flipud,
        5: lambda a: a.T,
        6: lambda a: np.rot90(a, -1),   # Pillow's ROTATE_270 = a quarter turn clockwise
        7: lambda a: np.rot90(a, 2).T,
        8: lambda a: np.rot90(a, 1),
    }
    return turns[orientation](scores) if orientation in turns else scores


def _grid(scores: np.ndarray, orientation: int, box: tuple[float, float, float, float]) -> SuspicionGrid:
    """Heatmap grid from stored-orientation scores. `box` is the checked
    area as (left, top, right, bottom), 0-1 of the stored photo; both the
    scores and the box are turned upright."""
    (x1, y1), (x2, y2) = (_upright_point(box[0], box[1], orientation), _upright_point(box[2], box[3], orientation))
    left, top = min(x1, x2), min(y1, y2)
    return make_grid(
        _upright_scores(scores, orientation),
        covered_width=abs(x2 - x1),
        covered_height=abs(y2 - y1),
        left=left,
        top=top,
    )


def _preview(level: np.ndarray, orientation: int) -> str:
    """Ghost map: grey squares, dark = little change at that quality."""
    shown = (np.clip(level, 0, 1) * 235 + 10).astype(np.uint8)
    picture = Image.fromarray(_upright(shown, orientation))
    picture = picture.resize((picture.width * 8, picture.height * 8), Image.Resampling.NEAREST)
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    return webp_data_url(picture)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_jpeg_ghost(data: bytes) -> JpegGhostResult:
    """Look for parts of a JPEG that were saved at a different quality before."""
    result = JpegGhostResult()
    last = analyze_jpeg_quality(data).estimated_quality
    if last is None:
        return result                       # not a JPEG (or unreadable tables)
    try:
        with Image.open(io.BytesIO(data)) as img:
            orientation = int(img.getexif().get(0x0112, 1))
            grey = img.convert("L")
    except Exception:
        return result

    # Very big photo: a centre crop that starts on the 8 x 8 grid.
    w, h = grey.size
    left = top = 0
    if w * h > MAX_ANALYSIS_PIXELS:
        side = int(MAX_ANALYSIS_PIXELS**0.5)
        cw, ch = min(w, side), min(h, MAX_ANALYSIS_PIXELS // min(w, side))
        left, top = (w - cw) // 2 // 8 * 8, (h - ch) // 2 // 8 * 8
        grey = grey.crop((left, top, left + cw, top + ch))
        result.cropped = True
    # Whole squares only (cut on the right and bottom, so the grid stays put).
    cw, ch = grey.width // SQUARE * SQUARE, grey.height // SQUARE * SQUARE
    if min(cw, ch) < SQUARE * 8:
        return result                       # too small to say anything
    grey = grey.crop((0, 0, cw, ch))

    result.applicable = True
    result.last_quality = last
    qualities = list(range(LOWEST_QUALITY, last - GAP_BELOW_LAST + 1, QUALITY_STEP))
    result.qualities_tested = qualities
    if len(qualities) < MIN_QUALITIES:
        result.findings.append(_info(
            "Saved at too low a quality to look for earlier saves",
            f"The photo was last saved at about quality {last}. A ghost of an earlier save only shows when that save "
            "was at a lower quality, and there is too little room below this one to test.",
        ))
        return result

    # ---- Steps 2-3: change per square at every quality ----
    pixels = np.asarray(grey, dtype=np.float32)
    change = np.stack([_smooth3(_square_mean((pixels - _resave(grey, q)) ** 2)) for q in qualities])
    detail = _square_mean(pixels**2) - _square_mean(pixels) ** 2
    detailed = np.sqrt(np.maximum(detail, 0)) >= MIN_DETAIL
    if detailed.mean() < 0.2:
        result.findings.append(_info(
            "Too little detail to look for ghosts",
            "Most of the photo is flat (sky, walls, plain background). Flat areas barely change when re-saved, so "
            "they carry no readable ghost.",
        ))
        return result

    # ---- Step 4: dips ----
    depth = _dips(change)
    best = depth.argmax(axis=0)                       # where each square's deepest dip is
    has_ghost = (depth.max(axis=0) >= GHOST_DIP) & detailed

    # ---- Step 5: one ghost for (most of) the photo? ----
    ghost_counts = np.bincount(best[has_ghost], minlength=len(qualities))
    common = int(ghost_counts.argmax())
    # A ghost one step either side counts as the same (the earlier quality
    # often lies between two tested ones).
    near_common = has_ghost & (np.abs(best - common) <= 1)
    share = float(near_common.sum() / detailed.sum())

    if share >= MAJORITY:
        result.earlier_quality = qualities[common]
        result.ghost_share = round(share, 3)
        # Suspicious: detailed squares with clearly NO dip at the common quality.
        around = depth[max(0, common - 1) : common + 2].max(axis=0)
        flagged = detailed & (around < NO_GHOST_DIP)
        map_index = common
        # Heatmap: 0 while the dip is still clear, 1 once it is clearly missing.
        scores = (GHOST_DIP - around) / (GHOST_DIP - NO_GHOST_DIP)
    else:
        flagged = has_ghost
        map_index = common if ghost_counts.any() else None
        # Heatmap: 0 up to a faint dip, 1 at a real ghost.
        scores = (depth.max(axis=0) - NO_GHOST_DIP) / (GHOST_DIP - NO_GHOST_DIP)

    rows, cols = flagged.shape
    scores = np.where(detailed, np.clip(scores, 0.0, 1.0), 0.0)
    # Two levels, like ELA's hotspots: real areas (same size rule as the
    # findings) seed, and raised squares touching them join; the rest is 0.
    real = np.zeros_like(flagged)
    for area in _group_areas(flagged):
        if MIN_AREA_SHARE <= len(area) / (rows * cols) <= MAX_AREA_SHARE:
            r, c = zip(*area)
            real[list(r), list(c)] = True
    keep = np.zeros_like(flagged)
    for group in _group_areas(scores > 0):
        r, c = (list(v) for v in zip(*group))
        if real[r, c].any():
            keep[r, c] = True
    scores = np.where(keep, scores, 0.0)
    result.grid = _grid(
        scores, orientation, (left / w, top / h, (left + cw) / w, (top + ch) / h)
    )
    candidates = []
    for area in _group_areas(flagged):
        size = len(area) / (rows * cols)
        if not MIN_AREA_SHARE <= size <= MAX_AREA_SHARE:
            continue
        r = np.array([p[0] for p in area])
        c = np.array([p[1] for p in area])
        ghost_q = None
        if result.earlier_quality is None:
            ghost_q = qualities[int(np.bincount(best[r, c]).argmax())]
        candidates.append((size, r, c, ghost_q))
    candidates.sort(key=lambda a: -a[0])

    for size, r, c, ghost_q in candidates[:MAX_AREAS]:
        # Centre in stored orientation (square units -> 0-1 of the whole photo).
        y = (top + (r.mean() + 0.5) * SQUARE) / h
        x = (left + (c.mean() + 0.5) * SQUARE) / w
        x, y = _upright_point(x, y, orientation)
        result.areas.append(GhostArea(x=round(x, 4), y=round(y, 4), area_share=round(size, 4), ghost_quality=ghost_q))

    if map_index is not None:
        # Each square's change at the map quality, as a share of its own
        # largest change: removes the effect of texture, keeps the ghost.
        level = change[map_index] / np.maximum(change.max(axis=0), 1e-6)
        level[~detailed] = 1.0
        result.map_quality = qualities[map_index]
        result.image = _preview(level, orientation)

    # ---- Findings ----
    if result.earlier_quality is not None:
        result.findings.append(_info(
            "Photo was saved as a JPEG before",
            f"Most of the photo carries the ghost of an earlier save at about quality {result.earlier_quality}, "
            f"before the last save at about {last}. That is common and innocent: chat apps, websites and editors "
            "re-save photos. It only matters if some area does NOT share it.",
        ))
    for number, area in enumerate(result.areas, start=1):
        if area.ghost_quality is None:
            detail_text = (
                f"The rest of the photo was saved at about quality {result.earlier_quality} before, but this area "
                "was not: it carries no ghost of that save. It was most likely pasted in from another picture after "
                "that earlier save."
            )
        else:
            detail_text = (
                f"This area carries the ghost of an earlier save at about quality {area.ghost_quality} that the rest "
                "of the photo does not have. It was most likely pasted in from another JPEG."
            )
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.MEDIUM,
            title="Area with a different JPEG history" + (f" ({number})" if len(result.areas) > 1 else ""),
            detail=detail_text + " The ghost map in the JPEG ghosts tab shows it.",
            evidence={
                "marker": {"x": area.x, "y": area.y},
                "area_share": area.area_share,
                "ghost_quality": area.ghost_quality,
                "photo_earlier_quality": result.earlier_quality,
            },
        ))
    if not result.areas:
        result.findings.append(_info(
            "Every part has the same JPEG history",
            "No area was saved at a different quality from the rest. Note: a piece moved by a few pixels, or a "
            "photo whose earlier save was at a higher quality than the last, keeps no ghost.",
        ))
    return result


def _upright_point(x: float, y: float, orientation: int) -> tuple[float, float]:
    """Move a 0-1 point from the stored picture to the upright one."""
    return {
        2: (1 - x, y), 3: (1 - x, 1 - y), 4: (x, 1 - y),
        5: (y, x), 6: (1 - y, x), 7: (1 - y, 1 - x), 8: (y, 1 - x),
    }.get(orientation, (x, y))


def _info(title: str, detail: str) -> Finding:
    return Finding(tool=TOOL, severity=Severity.INFO, title=title, detail=detail)
