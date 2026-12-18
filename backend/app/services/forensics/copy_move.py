"""
copy_move.py  -  Phase 3 tool: copy-move (clone) detection.

WHAT IT DOES:
    Looks for a part of the photo that was copied and pasted somewhere else
    in the SAME photo: a "clone stamp" over something to hide it, a doubled
    person in a crowd, an extra boat on the sea.

    `analyze_copy_move(data)` returns:
        - up to 2 cloned pairs: where the two copies are, how far apart, how big
        - a picture with both copies coloured in, for the website slider
        - Findings (HIGH, with a marker on one copy and the other's position)

HOW IT WORKS (classic "block matching"):
    1. The photo is made grey and shrunk to at most 640 px (fast, and small
       JPEG differences between the two copies fade away), then lightly
       blurred: after shrinking, the two copies sit on slightly different
       pixel grids, and the blur makes that small offset harmless.
    2. Every 16 x 16 block (starting at every pixel) is described by 16
       numbers: the average of each of its 4 x 4 sub-squares.
    3. Flat blocks (plain sky, a white wall) are skipped: they look alike
       everywhere without anything being copied.
    4. All blocks are SORTED by their 16 numbers, so blocks that look the
       same end up next to each other in the list (sorted twice, with the
       rounding moved half a step, so twins on a rounding edge are not
       split up). Neighbours in the list
       whose numbers are almost equal are a matching pair, if their average
       COLOUR matches too (a tan and a gold shape can have the same grey).
    5. For every pair, the SHIFT between them is noted (e.g. 160 px right,
       40 px down). By chance, a few pairs can match with random shifts. A
       real clone gives HUNDREDS of pairs with the SAME shift, all inside
       one solid area. That is the evidence.

AVOIDING FALSE ALARMS:
    - Copies must be at least 2.5 blocks apart (neighbouring blocks of a
      smooth area are always alike).
    - Repeating patterns (tiles, bricks, fences, windows, waves) also give
      many pairs with one shift. The difference is in the BLOCKS: in a
      pattern, each block matches several partners at DIFFERENT shifts
      (every tile matches the next one, and the one after that). In a
      clone, each block has essentially ONE twin. So a shift whose blocks
      mostly also match at other shifts is set aside as a pattern.
    - The matching blocks must form one solid area, not scattered dots.
    - Computer-drawn pictures (text, logos, icons, charts, screenshots)
      repeat shapes by design: every "E" in a sign is pixel-identical. In
      such areas many pixels are PERFECTLY flat (their 3 x 3 neighbourhood
      changes by GRAPHIC_RANGE or less), which camera photos never are:
      sensor grain is everywhere. Measured: 47-69 % flat for drawn text
      (JPEG 75-95, PNG), 0-0.1 % for photo texture (even JPEG 50). A twin
      whose area is over GRAPHIC_SHARE flat is reported as LOW "A shape
      repeats in a drawn graphic", not HIGH: a copied digit in a
      screenshot is still worth a look, but repeated letters are normal.

LIMITS:
    Finds copies moved without turning or resizing (the usual clone-stamp
    or copy-paste). A copy that was rotated or scaled is not found yet.
    Very small copies (under about 32 x 32 px once the photo is shrunk to
    640 px, i.e. about 5 % of its side), and copies saved
    again at low JPEG quality more than once, can be missed.

SUSPICION GRID (Phase 7, forensic heatmap):
    The result also keeps a 0-1 grid (`grid`) for the heatmap. Unlike ELA
    and noise, copy-move has no "somewhat raised": a block either has an
    exact twin or it does not. So the grid is made of 8 x 8 px cells (at
    the 640 px analysis size) and each cell's value is the SHARE of it
    covered by a copy: 1 inside a copy, 0 elsewhere, in between only on
    a copy's border. BOTH copies light up, since we cannot tell which
    one is the original.
    Twins in a drawn graphic (repeated letters, icons) are left OUT of the
    grid: they are normal by design, and would light up every sign and
    screenshot. Their LOW finding still tells the user.
    When the check ran and found nothing, the grid is all 0 ("looked,
    nothing here"); when it could not run, there is no grid. Server-only:
    not sent to the browser.
"""

import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.core.data_url import MAP_MAX_SIDE, webp_data_url
from app.schemas.finding import Finding, Severity
from app.services.forensics.suspicion_grid import SuspicionGrid, make_grid

TOOL = "copy-move"

MAX_SIDE = 640          # analysis size (longest side, pixels)
BLOCK = 16              # block size at analysis size
CELL = 4                # 4 x 4 sub-squares per block -> 16 numbers
STEP = 1                # a block starts at every pixel (a step of 2 misses odd shifts)
SMOOTH = 1              # light blur (box radius, applied twice) before comparing
MIN_STD = 6.0           # flatter blocks are skipped
FEATURE_TOLERANCE = 4.0 # biggest allowed difference of any of the 16 numbers
COLOUR_TOLERANCE = 6.0  # biggest allowed difference of the block's average red, green or blue
NEIGHBOURS = 4          # compare each block with the next 4 in the sorted list
MIN_DISTANCE = 40       # copies at least this far apart (analysis pixels)
MIN_PAIRS = 50          # a clone needs at least this many matching blocks (at STEP 2)
PATTERN_SHARE = 0.5     # this share of a shift's blocks also match at other shifts: a pattern
MIN_SOLID = 0.6         # the largest solid group must hold this share of the matches
MAX_CLONES = 2
MAX_SHIFTS_CHECKED = 20 # only the strongest shifts are looked at (patterns make hundreds)
GRAPHIC_RANGE = 2       # a pixel whose 3 x 3 neighbourhood varies this little is "perfectly flat"
GRAPHIC_SHARE = 0.3     # twins whose area is more flat than this: a drawn graphic (LOW)
PREVIEW_MAX_SIDE = MAP_MAX_SIDE
GRID_CELL = 8           # heatmap grid: cell size at analysis size (640 px -> 80 cells)


class ClonePair(BaseModel):
    """Two areas that are copies of each other. Positions are 0-1."""

    a_x: float
    a_y: float
    b_x: float
    b_y: float
    shift_x: int          # pixels in the original photo, from A to B
    shift_y: int
    area_share: float     # share of the photo each copy covers
    matches: int          # matching blocks behind it
    flat_share: float = 0.0   # share of perfectly flat pixels in both copies
    graphic: bool = False     # computer-drawn (text, logo, icon): LOW, not HIGH


class CopyMoveResult(BaseModel):
    """What the copy-move check found."""

    applicable: bool = False
    analysed_width: int | None = None
    analysed_height: int | None = None
    blocks_compared: int = 0
    pattern_detected: bool = False      # a repeating pattern was found and set aside
    clones: list[ClonePair] = Field(default_factory=list)
    # Picture with both copies coloured in, "data:image/webp;base64,...".
    image: str | None = None
    findings: list[Finding] = Field(default_factory=list)
    # Cell-by-cell 0-1 map for the forensic heatmap. Server-only (exclude=True):
    # not in the API response, the OpenAPI types or the JSON report.
    grid: SuspicionGrid | None = Field(default=None, exclude=True)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _box_mean(grey: np.ndarray, size: int) -> np.ndarray:
    """Mean of every size x size window, via a summed-area table. Result[y, x]
    is the window whose top-left corner is (y, x)."""
    s = np.pad(grey, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    return (s[size:, size:] - s[:-size, size:] - s[size:, :-size] + s[:-size, :-size]) / (size * size)


def _smooth(a: np.ndarray, radius: int) -> np.ndarray:
    """Light blur: a (2r+1) box mean, done twice (close to a Gaussian). Edges
    are padded so the size stays the same."""
    size = 2 * radius + 1
    for _ in range(2):
        a = _box_mean(np.pad(a, radius, mode="edge"), size)
    return a


def _features(grey: np.ndarray, rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Step 2-3: the 16 numbers of every non-flat block, its average colour
    (red, green, blue), and its top-left corner."""
    h, w = grey.shape
    cells = _box_mean(grey, CELL)
    mean = _box_mean(grey, BLOCK)
    mean_sq = _box_mean(grey * grey, BLOCK)
    ys, xs = np.mgrid[0 : h - BLOCK + 1 : STEP, 0 : w - BLOCK + 1 : STEP]
    ys, xs = ys.ravel(), xs.ravel()
    std = np.sqrt(np.maximum(mean_sq[ys, xs] - mean[ys, xs] ** 2, 0))
    keep = std >= MIN_STD
    ys, xs = ys[keep], xs[keep]
    offsets = [(i * CELL, j * CELL) for i in range(BLOCK // CELL) for j in range(BLOCK // CELL)]
    feats = np.stack([cells[ys + dy, xs + dx] for dy, dx in offsets], axis=1)
    colour = np.stack([_box_mean(rgb[..., c], BLOCK)[ys, xs] for c in range(3)], axis=1)
    return feats.astype(np.float32), colour.astype(np.float32), np.stack([ys, xs], axis=1)


def _matching_pairs(feats: np.ndarray, colour: np.ndarray, pos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Step 4-5: sort, compare with the next few, return (shifts, first block's position)."""
    shifts, starts = [], []
    # Sort twice, with the rounding moved by half a step the second time:
    # two twins that sit just either side of a rounding edge end up far
    # apart in one order but next to each other in the other.
    orders = []
    for offset in (0.0, 0.5):
        keys = np.floor(feats / (2 * FEATURE_TOLERANCE) + offset).astype(np.int32)
        orders.append(np.lexsort(keys.T[::-1]))
    for order, k in ((o, k) for o in orders for k in range(1, NEIGHBOURS + 1)):
        a, b = order[:-k], order[k:]
        close = (np.abs(feats[a] - feats[b]).max(axis=1) <= FEATURE_TOLERANCE) & (
            np.abs(colour[a] - colour[b]).max(axis=1) <= COLOUR_TOLERANCE
        )
        a, b = a[close], b[close]
        d = pos[b] - pos[a]
        far = np.hypot(d[:, 0], d[:, 1]) >= MIN_DISTANCE
        a, b, d = a[far], b[far], d[far]
        # One direction per shift: dy > 0, or dy == 0 and dx > 0.
        flip = (d[:, 0] < 0) | ((d[:, 0] == 0) & (d[:, 1] < 0))
        d[flip] *= -1
        first = np.where(flip[:, None], pos[b], pos[a])
        shifts.append(d)
        starts.append(first)
    if not shifts:
        return np.zeros((0, 2), int), np.zeros((0, 2), int)
    shifts, starts = np.concatenate(shifts), np.concatenate(starts)
    # The two sort orders find many pairs twice: keep each pair once. Each
    # pair is written as ONE whole number first (np.unique on rows is slow).
    h, w = int(pos[:, 0].max()) + 1, int(pos[:, 1].max()) + 1
    code = (_shift_code(shifts, w) * h + starts[:, 0]) * w + starts[:, 1]
    _, first = np.unique(code, return_index=True)
    return shifts[first], starts[first]


def _shift_code(shifts: np.ndarray, w: int) -> np.ndarray:
    """One whole number per (dy, dx) shift. dy >= 0 and |dx| < w + 1."""
    return shifts[:, 0].astype(np.int64) * (2 * w + 3) + shifts[:, 1] + w + 1


def _largest_solid_group(points: np.ndarray) -> np.ndarray:
    """Positions (on the 2-px grid) of the biggest group of touching blocks."""
    grid = {(int(y) // STEP, int(x) // STEP) for y, x in points}
    best: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for start in grid:
        if start in seen:
            continue
        group, queue = [], [start]
        seen.add(start)
        while queue:
            r, c = queue.pop()
            group.append((r, c))
            for nr in (r - 1, r, r + 1):
                for nc in (c - 1, c, c + 1):
                    if (nr, nc) in grid and (nr, nc) not in seen:
                        seen.add((nr, nc))
                        queue.append((nr, nc))
        if len(group) > len(best):
            best = group
    return np.array(best, dtype=int) * STEP


def _flat_map(grey: np.ndarray) -> np.ndarray:
    """True where a pixel's 3 x 3 neighbourhood varies by GRAPHIC_RANGE or
    less: drawn graphics have many such pixels, camera photos almost none."""
    h, w = grey.shape
    padded = np.pad(grey, 1, mode="edge")
    window = np.stack([padded[dy : dy + h, dx : dx + w] for dy in range(3) for dx in range(3)])
    return (window.max(axis=0) - window.min(axis=0)) <= GRAPHIC_RANGE


def _grid(copies: np.ndarray) -> SuspicionGrid:
    """Heatmap grid: share of each GRID_CELL x GRID_CELL cell covered by a copy."""
    h, w = copies.shape
    rows, cols = h // GRID_CELL, w // GRID_CELL
    share = copies[: rows * GRID_CELL, : cols * GRID_CELL].reshape(rows, GRID_CELL, cols, GRID_CELL).mean(axis=(1, 3))
    return make_grid(share, covered_width=cols * GRID_CELL / w, covered_height=rows * GRID_CELL / h)


def _preview(grey: np.ndarray, regions: list[tuple[np.ndarray, np.ndarray]]) -> str:
    """Faded grey photo with copy A in saffron and copy B in teal."""
    base = (grey * 0.55 + 255 * 0.3).clip(0, 255)
    rgb = np.repeat(base[..., None], 3, axis=2)
    colours = (np.array([232, 155, 40]), np.array([20, 150, 150]))
    for a_pos, b_pos in regions:
        for points, colour in ((a_pos, colours[0]), (b_pos, colours[1])):
            mask = np.zeros(grey.shape, dtype=bool)
            for y, x in points:
                mask[y : y + BLOCK, x : x + BLOCK] = True
            rgb[mask] = rgb[mask] * 0.35 + colour * 0.65
    picture = Image.fromarray(rgb.astype(np.uint8), "RGB")
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    return webp_data_url(picture)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_copy_move(data: bytes) -> CopyMoveResult:
    """Look for parts of the photo that appear twice."""
    result = CopyMoveResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            picture = ImageOps.exif_transpose(img).convert("RGB")   # upright, so markers line up
    except Exception:
        return result

    scale = min(1.0, MAX_SIDE / max(picture.size))
    if scale < 1.0:
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.Resampling.BOX)
    rgb = np.asarray(picture, dtype=np.float64)
    grey = np.asarray(picture.convert("L"), dtype=np.float64)
    # Shrinking puts the two copies on slightly different pixel grids (a
    # 401 px shift becomes 213.9 px). A light blur makes that tiny offset
    # matter much less, so the copies still look alike.
    smooth_grey = _smooth(grey, SMOOTH) if SMOOTH else grey
    smooth_rgb = np.stack([_smooth(rgb[..., c], SMOOTH) for c in range(3)], axis=2) if SMOOTH else rgb
    h, w = grey.shape
    if min(h, w) < BLOCK * 4:
        return result

    result.applicable = True
    result.analysed_width, result.analysed_height = w, h

    feats, colour, pos = _features(smooth_grey, smooth_rgb)
    min_pairs = round(MIN_PAIRS * (2 / STEP) ** 2)   # same AREA whatever the step
    result.blocks_compared = int(len(feats))
    shifts, starts = (
        _matching_pairs(feats, colour, pos) if len(feats) > 1 else (np.zeros((0, 2), int), np.zeros((0, 2), int))
    )

    clones: list[tuple[ClonePair, np.ndarray, np.ndarray]] = []
    copies_mask = np.zeros((h, w), dtype=bool)   # both copies of every real (non-graphic) clone
    flat_map: np.ndarray | None = None      # made only when a twin is found
    if len(shifts):
        _, first, counts = np.unique(_shift_code(shifts, w), return_index=True, return_counts=True)
        unique = shifts[first]
        strong = [i for i in np.argsort(-counts)[:MAX_SHIFTS_CHECKED] if counts[i] >= min_pairs]
        # For every block that takes part in a pair (at either end): the
        # smallest and largest shift it was matched at. Used to tell
        # patterns from clones without looping over the pairs in Python.
        ends = np.concatenate([starts, starts + shifts])
        both = np.concatenate([shifts, shifts])
        block_id = ends[:, 0] * w + ends[:, 1]
        low = np.full((h * w, 2), np.iinfo(np.int32).max, dtype=np.int64)
        high = np.full((h * w, 2), np.iinfo(np.int32).min, dtype=np.int64)
        np.minimum.at(low, block_id, both)
        np.maximum.at(high, block_id, both)
        for i in strong:
            dy, dx = (int(v) for v in unique[i])
            # Merge shifts 1-2 px away (tiny JPEG wobble) into this one.
            near = np.abs(shifts - unique[i]).max(axis=1) <= 2
            points = starts[near]
            # Repeating pattern? Pattern blocks ALSO match at clearly
            # different shifts; a cloned block has one twin. Keep only the
            # blocks whose every shift is within 2 px of this one: a pure
            # pattern has (almost) none left, while a clone over partly
            # patterned ground keeps its unique parts.
            ids = points[:, 0] * w + points[:, 1]
            unique_twins = ((low[ids] >= unique[i] - 2) & (high[ids] <= unique[i] + 2)).all(axis=1)
            if unique_twins.mean() < 1 - PATTERN_SHARE:
                result.pattern_detected = True
            points = points[unique_twins]
            if len(points) < min_pairs:
                continue
            solid = _largest_solid_group(points)
            if len(solid) < min_pairs or len(solid) < MIN_SOLID * len(points):
                continue
            # Skip shifts that describe an area already reported.
            if any(abs(dy - c.shift_y * scale) <= 4 and abs(dx - c.shift_x * scale) <= 4 for c, _, _ in clones):
                continue
            a_centre = solid.mean(axis=0) + BLOCK / 2
            b_centre = a_centre + (dy, dx)
            covered = np.zeros((h, w), dtype=bool)
            both_copies = np.zeros((h, w), dtype=bool)
            for y, x in solid:
                covered[y : y + BLOCK, x : x + BLOCK] = True
                both_copies[y : y + BLOCK, x : x + BLOCK] = True
                both_copies[y + dy : y + dy + BLOCK, x + dx : x + dx + BLOCK] = True
            if flat_map is None:
                flat_map = _flat_map(grey)          # the unblurred grey: blur would hide grain
            flat_share = float(flat_map[both_copies].mean())
            if flat_share <= GRAPHIC_SHARE:      # drawn-graphic twins stay off the heatmap
                copies_mask |= both_copies
            clones.append((
                ClonePair(
                    a_x=round(float(a_centre[1] / w), 4), a_y=round(float(a_centre[0] / h), 4),
                    b_x=round(float(b_centre[1] / w), 4), b_y=round(float(b_centre[0] / h), 4),
                    shift_x=round(dx / scale), shift_y=round(dy / scale),
                    area_share=round(float(covered.mean()), 4),
                    matches=int(len(solid)),
                    flat_share=round(flat_share, 3),
                    graphic=flat_share > GRAPHIC_SHARE,
                ),
                solid,
                solid + np.array([dy, dx]),
            ))
            if len(clones) >= MAX_CLONES:
                break

    result.clones = [c for c, _, _ in clones]
    result.grid = _grid(copies_mask)
    if clones:
        result.image = _preview(grey, [(a, b) for _, a, b in clones])

    # ---- Findings ----
    for number, clone in enumerate(result.clones, start=1):
        suffix = f" ({number})" if len(result.clones) > 1 else ""
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW if clone.graphic else Severity.HIGH,
            title=("A shape repeats in a drawn graphic" if clone.graphic else "Part of the image appears twice") + suffix,
            detail=(
                f"A shape has an exact twin {abs(clone.shift_x)} px across and {abs(clone.shift_y)} px down from it, "
                f"in an area that is {round(clone.flat_share * 100)} % perfectly flat: drawn by a computer (text, a "
                "logo, an icon or a screenshot), where letters and shapes repeat by design. Usually harmless, but in "
                "a screenshot of a bill or a chat, check that a copied digit or word did not replace another one. "
                "Both copies are coloured in the Copy-move tab."
                if clone.graphic else
                f"An area of the photo has an exact twin {abs(clone.shift_x)} px across and {abs(clone.shift_y)} px "
                "down from it. Real scenes almost never repeat pixel for pixel, so one of the two was most likely "
                "copied over the other, often to hide or duplicate something. Both copies are coloured in the "
                "Copy-move tab."
            ),
            evidence={
                "marker": {"x": clone.a_x, "y": clone.a_y},
                "other_copy": {"x": clone.b_x, "y": clone.b_y},
                "shift": {"x": clone.shift_x, "y": clone.shift_y},
                "area_share": clone.area_share,
                "matching_blocks": clone.matches,
                "flat_share": clone.flat_share,
            },
        ))
    if not result.clones:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Repeating pattern, but no copied area" if result.pattern_detected else "No copied areas found",
            detail=(
                "The photo has a regular pattern (tiles, bricks, a fence ...) whose parts look alike. That was set "
                "aside: it repeats in steps, which a pasted copy does not."
                if result.pattern_detected else
                "No part of the photo has an exact twin elsewhere in it. Copies that were turned or resized are not "
                "found by this check yet."
            ),
        ))
    return result
