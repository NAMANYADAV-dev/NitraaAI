"""
noise.py  -  Phase 3 tool: does the grain match across the whole photo?

WHAT IT DOES:
    Every camera sensor adds a fine, random grain ("noise") to the whole
    photo. Lens blur, focus and lighting change the PICTURE, but the grain is
    added afterwards by the sensor, so it is spread evenly over the frame.

    `analyze_noise(data)` measures how much grain each small square of the
    photo has, and looks for areas with clearly LESS grain than similar
    areas elsewhere. It returns:
        - a noise map picture (bright = more grain) for the website slider
        - up to 3 hotspots: areas with unusually little grain, with markers
        - Findings

WHY IT MATTERS FOR FORENSICS:
    Retouching tools (blur, heal, clone, "remove object"), a patch pasted from
    a cleaner photo, or AI-filled areas usually lack the sensor's grain. Such
    a smooth island inside a grainy photo is a strong hint, and it shows up
    even when ELA and the thumbnail have nothing to say (PNG, no EXIF).

HOW THE GRAIN IS MEASURED (three ideas):
    1. Grain lives in the tiniest details. A 2x2 "diagonal difference"
       (a - b - c + d) / 2 cancels smooth shading and edges along rows or
       columns, and keeps mostly grain. (This is the "HH" part of a Haar
       wavelet.)
    2. Per square, the typical size of that difference is taken as a
       TRIMMED average: the biggest 20 % of values (real edges that slipped
       through) are dropped, and the rest is averaged as a root mean square:
            noise = rms(smallest 80 % of HH) / 0.6616
       0.6616 is what that trimmed value is for pure grain with a standard
       deviation of 1, so the result is on the usual "standard deviation"
       scale. (A plain median is too coarse here: JPEG pixels are whole
       numbers, so the median can only jump in steps.)
    3. Fair comparison: grain depends on brightness (dark areas are grainier
       on most sensors) and phones smooth flat areas more than detailed ones.
       So each square is compared only with squares of SIMILAR brightness and
       SIMILAR detail, never sky with grass.

    A square is "too smooth" when its grain is below 35 % of the typical
    grain of its group. Clipped areas (pure white or black) have no grain at
    all and are skipped.

LIMITS (said honestly in the findings):
    - Strongly compressed or heavily denoised photos have almost no grain
      left; then there is nothing to compare and the tool says so.
    - A naturally very smooth object (a car's paint, a screen) can stand
      out too, so this is a hint (LOW), MEDIUM only when the area is both
      large and almost grain-free.

SUSPICION GRID (Phase 7, forensic heatmap):
    The result also keeps the whole grid of squares as a 0-1 "how much
    does this square stand out" map (`grid`), for the heatmap. Here
    "standing out" means TOO LITTLE grain: a square scores 0 while it has
    at least 60 % of its group's grain, and climbs in a straight line to
    1 at 35 % (the hotspot rule). Clipped squares, squares whose group is
    too clean to judge, and every square in the "no grain at all" and
    "grain varies everywhere" cases stay 0 / give no grid, the same way
    they give no hotspot. The grid is server-only: not sent to the browser.
"""

import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.core.data_url import MAP_MAX_SIDE, webp_data_url
from app.schemas.finding import Finding, Severity
from app.services.forensics.suspicion_grid import SuspicionGrid, make_grid

TOOL = "noise"

MAX_ANALYSIS_PIXELS = 16_000_000   # bigger images are scaled down first
PREVIEW_MAX_SIDE = MAP_MAX_SIDE
MIN_SQUARES_PER_SIDE = 24          # square size is chosen to give at least this many

TRIM_KEEP = 0.80                   # keep the smallest 80 % of differences (drop edges)
TRIMMED_SCALE = 0.6616             # trimmed RMS of pure grain with standard deviation 1
MIN_NOISE = 0.6                    # grain of the grainier parts below this: too clean to compare
GRAINY_PART = 75                   # percentile used as "the grainier parts" of the photo
LOW_RATIO = 0.35                   # a square below this share of its group's grain stands out
STRONG_RATIO = 0.20                # ... below this, it is almost grain-free
SOMEWHAT_LOW_RATIO = 0.60          # heatmap grid: 0 at this share of the group's grain, 1 at LOW_RATIO
MIN_GROUP = 8                      # a brightness/detail group needs this many squares
MIN_AREA_SQUARES = 2               # a hotspot needs at least this many squares
STRONG_AREA_SHARE = 0.02           # a MEDIUM hotspot covers at least 2 % of the photo
WIDESPREAD_SHARE = 0.25            # more than this smooth: phone processing, not an edit
MAX_HOTSPOTS = 3
CLIP_LOW, CLIP_HIGH = 8, 247       # squares this dark/bright are clipped: no grain to read


class NoiseHotspot(BaseModel):
    """One area with unusually little grain."""

    x: float              # centre, 0 = left, 1 = right
    y: float              # centre, 0 = top, 1 = bottom
    ratio: float          # its grain as a share of similar areas (0.1 = 10 %)
    area_share: float     # share of the photo it covers


class NoiseResult(BaseModel):
    """What the noise check found."""

    applicable: bool = False
    analysed_width: int | None = None
    analysed_height: int | None = None
    downscaled: bool = False
    square_size: int | None = None        # pixels per side of one measured square
    typical_noise: float | None = None    # median grain of the photo (0-255 scale)
    smooth_share: float | None = None     # share of squares that stood out as too smooth
    # The noise map as "data:image/webp;base64,..." (bright = more grain).
    image: str | None = None
    hotspots: list[NoiseHotspot] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    # Square-by-square 0-1 map for the forensic heatmap. Server-only (exclude=True):
    # not in the API response, the OpenAPI types or the JSON report.
    grid: SuspicionGrid | None = Field(default=None, exclude=True)


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------
def _noise_map(grey: np.ndarray, square: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per square: grain level, average brightness, amount of detail."""
    g = grey[: grey.shape[0] // 2 * 2, : grey.shape[1] // 2 * 2]
    hh = (g[0::2, 0::2] - g[0::2, 1::2] - g[1::2, 0::2] + g[1::2, 1::2]) / 2.0  # step 1
    half = square // 2
    rows, cols = hh.shape[0] // half, hh.shape[1] // half

    def per_square(values: np.ndarray, size: int) -> np.ndarray:
        return values[: rows * size, : cols * size].reshape(rows, size, cols, size).swapaxes(1, 2).reshape(rows, cols, -1)

    # Step 2: trimmed root mean square per square.
    values = np.sort(np.abs(per_square(hh, half)), axis=2)
    keep = max(1, int(values.shape[2] * TRIM_KEEP))
    noise = np.sqrt((values[:, :, :keep] ** 2).mean(axis=2)) / TRIMMED_SCALE
    brightness = per_square(g, square).mean(axis=2)
    # Detail: how much the picture itself changes inside the square, read
    # from averages of 4 x 4 pixel blocks. Averaging 16 pixels cancels most
    # of the grain, so a smooth (healed) patch of sky still counts as "sky",
    # not as a different kind of area.
    # Averaging 16 pixels leaves grain / 4 behind, so that leftover is taken
    # out too: otherwise a grain-free patch would look "less detailed" than
    # the grainy sky around it and be compared only with itself.
    sub = 4
    coarse = g[: rows * square, : cols * square].reshape(rows * square // sub, sub, cols * square // sub, sub).mean(axis=(1, 3))
    raw_detail = per_square(coarse, square // sub).std(axis=2)
    detail = np.sqrt(np.maximum(raw_detail**2 - (noise / sub) ** 2, 0))
    return noise, brightness, detail


def _expected(noise: np.ndarray, brightness: np.ndarray, detail: np.ndarray, usable: np.ndarray) -> np.ndarray:
    """Step 3: each square's 'fair' grain = the median grain of squares with
    similar brightness (5 bands) and similar detail (3 bands)."""
    expected = np.full(noise.shape, np.nan)
    b_band = np.clip((brightness / 256 * 5).astype(int), 0, 4)
    cuts = np.quantile(detail[usable], [1 / 3, 2 / 3]) if usable.any() else [0, 0]
    d_band = np.digitize(detail, cuts)
    for b in range(5):
        for d in range(3):
            group = usable & (b_band == b) & (d_band == d)
            if group.sum() >= MIN_GROUP:
                expected[group] = np.median(noise[group])
    # Groups too small to judge: fall back to the brightness band alone.
    for b in range(5):
        band = usable & (b_band == b)
        missing = band & np.isnan(expected)
        if missing.any() and band.sum() >= MIN_GROUP:
            expected[missing] = np.median(noise[band])
    return expected


def _group_areas(flagged: np.ndarray) -> list[list[tuple[int, int]]]:
    """Join touching flagged squares into areas (flood fill, 8 neighbours)."""
    seen = np.zeros_like(flagged)
    areas: list[list[tuple[int, int]]] = []
    rows, cols = flagged.shape
    for start in zip(*np.nonzero(flagged)):
        if seen[start]:
            continue
        area, queue = [], [(int(start[0]), int(start[1]))]
        seen[start] = True
        while queue:
            r, c = queue.pop()
            area.append((r, c))
            for nr in range(max(0, r - 1), min(rows, r + 2)):
                for nc in range(max(0, c - 1), min(cols, c + 2)):
                    if flagged[nr, nc] and not seen[nr, nc]:
                        seen[nr, nc] = True
                        queue.append((nr, nc))
        areas.append(area)
    return areas


def _preview(noise: np.ndarray, size: tuple[int, int]) -> str:
    """Noise map, brightest = most grain, scaled up to the photo's shape."""
    top = float(np.percentile(noise, 98)) or 1.0
    levels = np.clip(noise / top * 255, 0, 255).astype(np.uint8)
    picture = Image.fromarray(levels, "L").resize(size, Image.Resampling.NEAREST)
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    return webp_data_url(picture)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_noise(data: bytes) -> NoiseResult:
    """Look for areas with unusually little sensor grain."""
    result = NoiseResult()

    try:
        with Image.open(io.BytesIO(data)) as img:
            # Upright, like the browser shows it, so markers line up.
            picture = ImageOps.exif_transpose(img).convert("L")
    except Exception:
        return result

    if picture.width * picture.height > MAX_ANALYSIS_PIXELS:
        factor = (MAX_ANALYSIS_PIXELS / (picture.width * picture.height)) ** 0.5
        picture = picture.resize((int(picture.width * factor), int(picture.height * factor)), Image.Resampling.BOX)
        result.downscaled = True

    grey = np.asarray(picture, dtype=np.float32)
    square = max(16, (min(grey.shape) // MIN_SQUARES_PER_SIDE) // 8 * 8)
    if min(grey.shape) < square * 4:
        return result  # too small to compare areas

    noise, brightness, detail = _noise_map(grey, square)
    result.applicable = True
    result.analysed_width, result.analysed_height = picture.width, picture.height
    result.square_size = square
    result.image = _preview(noise, picture.size)

    usable = (brightness > CLIP_LOW) & (brightness < CLIP_HIGH)
    if usable.sum() < MIN_GROUP * 2:
        result.findings.append(_info_finding("Too little usable area to compare grain", (
            "Most of the image is pure white or pure black, where there is no grain to measure.")))
        return result

    result.typical_noise = round(float(np.median(noise[usable])), 2)
    # "Is there grain at all?" is asked of the grainier parts: a phone may
    # smooth a big sky away and still leave plenty of grain elsewhere.
    if float(np.percentile(noise[usable], GRAINY_PART)) < MIN_NOISE:
        result.findings.append(_info_finding("Too little grain to compare", (
            "The image has almost no sensor grain left, so there is nothing to compare. This is normal for "
            "screenshots, drawings, strongly compressed or heavily smoothed photos.")))
        return result

    expected = _expected(noise, brightness, detail, usable)
    ratio = np.where(np.isfinite(expected) & (expected > 0), noise / np.where(expected > 0, expected, 1), 1.0)
    flagged = usable & np.isfinite(expected) & (expected >= MIN_NOISE) & (ratio < LOW_RATIO)
    result.smooth_share = round(float(flagged.sum() / max(1, usable.sum())), 3)

    if result.smooth_share > WIDESPREAD_SHARE:
        result.findings.append(_info_finding("Grain varies a lot across the whole image", (
            "Many parts of the image are much smoother than others. Phones and editing apps often smooth "
            "large areas on purpose, so no single area can be singled out.")))
        return result

    rows, cols = noise.shape
    # The heatmap grid: 0 at SOMEWHAT_LOW_RATIO of the group's grain or
    # more, rising in a straight line to 1 at LOW_RATIO (the hotspot rule)
    # or less. Only squares that can be judged at all may score.
    judged = usable & np.isfinite(expected) & (expected >= MIN_NOISE)
    ramp = (SOMEWHAT_LOW_RATIO - ratio) / (SOMEWHAT_LOW_RATIO - LOW_RATIO)
    result.grid = make_grid(
        np.where(judged, ramp, 0.0),
        covered_width=cols * square / picture.width,
        covered_height=rows * square / picture.height,
    )

    areas = [a for a in _group_areas(flagged) if len(a) >= MIN_AREA_SQUARES]
    areas.sort(key=lambda a: (len(a), -min(ratio[r, c] for r, c in a)), reverse=True)
    for area in areas[:MAX_HOTSPOTS]:
        area_ratio = float(np.median([ratio[r, c] for r, c in area]))
        result.hotspots.append(NoiseHotspot(
            x=round((np.mean([c for _, c in area]) + 0.5) / cols, 4),
            y=round((np.mean([r for r, _ in area]) + 0.5) / rows, 4),
            ratio=round(area_ratio, 3),
            area_share=round(len(area) / (rows * cols), 4),
        ))

    if not result.hotspots:
        result.findings.append(_info_finding("Grain is even across the image", (
            "Every part of the photo has about as much sensor grain as similar parts elsewhere. That is "
            "what an unedited photo looks like, but careful edits can still keep the grain.")))
    for number, spot in enumerate(result.hotspots, start=1):
        strong = spot.ratio < STRONG_RATIO and spot.area_share >= STRONG_AREA_SHARE
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.MEDIUM if strong else Severity.LOW,
            title="Area with unusually little grain" + (f" ({number})" if len(result.hotspots) > 1 else ""),
            detail=(
                f"This area has only about {spot.ratio:.0%} of the grain that similar parts of the photo have. "
                "The camera adds grain evenly, so a smooth island often means the area was blurred, healed, "
                "cloned or pasted in. A naturally very smooth object can do this too, so compare it with the "
                "picture."
            ),
            evidence={
                "marker": {"x": spot.x, "y": spot.y},
                "ratio": spot.ratio,
                "area_share": spot.area_share,
            },
        ))

    if result.downscaled:
        result.findings.append(_info_finding("Image was scaled down for the grain check", (
            "It is very large, so it was reduced to 16 megapixels first. Shrinking averages grain away a "
            "little, evenly over the whole image.")))
    return result


def _info_finding(title: str, detail: str) -> Finding:
    return Finding(tool=TOOL, severity=Severity.INFO, title=title, detail=detail)
