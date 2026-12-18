"""
ela.py  -  Phase 2 tool: Error Level Analysis (ELA).

WHAT IT DOES:
    `analyze_ela(data)` returns an ElaResult with:
        - an ELA picture (PNG, as a data URL the browser can show directly):
          bright = that part changed a lot when re-saved
        - up to 3 "hotspots": areas whose error level stands out from the
          rest of the image, each with a marker position (x, y from 0 to 1)
        - Findings, including the marker, so the saffron tag can be placed
          on the exact spot in the photo

HOW ELA WORKS:
    Every time a JPEG is saved, detail is rounded off. A photo that was
    saved once at one quality has settled into a fairly EVEN "error level":
    re-saving it again changes every part by a similar small amount.
    If a piece was pasted in, painted over or saved differently, that piece
    has NOT settled the same way, so re-saving changes it by a different
    amount. ELA re-saves the image at a fixed quality (90) and measures how
    much each pixel changed. Different areas then look brighter or darker.

HONEST LIMITS (also told to the user):
    - ELA shows a HINT, not proof. Sharp edges, fine texture, text and very
      bright or saturated colours naturally light up too.
    - It works best on JPEGs. PNGs and heavily re-shared images give much
      weaker or confusing results.
    - Tests showed that an UNEDITED photo with strong edges, text or bold
      shapes can produce hotspots just like a real edit. So hotspots are only
      "low" findings: worth a look, never a verdict on their own. Later
      tools (JPEG ghosts, noise, copy-move) confirm or rule them out.

SAFETY / SPEED:
    Very large images are scaled down to 16 megapixels before the maths, so
    one upload cannot use gigabytes of memory. The result says if that
    happened (scaling also weakens ELA, so the user should know).

SUSPICION GRID (Phase 7, forensic heatmap):
    Besides the 3 hotspots, the result also keeps the WHOLE grid of cells
    as a 0-1 "how much does this cell stand out" map (`grid`), for the
    heatmap. A cell scores 0 up to "somewhat raised" (the area rule below)
    and climbs to 1 at "standing out" (the hotspot rule). Both parts of
    the rule ramp: spreads above typical (3 -> 6) AND times the typical
    level (1.5x -> 2x); the lower of the two counts, so a cell reaches 1
    only when it meets the whole hotspot rule. Cells below the minimum
    level stay 0. No grid when the whole image
    stands out (same reason the hotspots are dropped then). The grid is
    server-only: it is not sent to the browser.
"""

import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.core.data_url import MAP_MAX_SIDE, webp_data_url
from app.schemas.finding import Finding, Severity
from app.services.forensics.suspicion_grid import SuspicionGrid, make_grid

TOOL = "ela"

RESAVE_QUALITY = 90              # quality we re-save at (a common ELA choice)
MAX_ANALYSIS_PIXELS = 16_000_000 # bigger images are scaled down first
PREVIEW_MAX_SIDE = MAP_MAX_SIDE           # the ELA picture sent to the browser

# A grid cell is "standing out" when its average error is far above the
# typical cell. "Typical" = the median; "far" is measured in robust spread
# (MAD), which ignores the few odd cells we are looking for.
HOTSPOT_SPREAD_LIMIT = 6.0       # at least this many spreads above typical...
HOTSPOT_MIN_RATIO = 2.0          # ...and at least 2x the typical level...
HOTSPOT_MIN_LEVEL = 1.0          # ...and not just tiny numbers (average change >= 1 of 255)
# Around a standing-out cell, neighbours that are only "somewhat raised"
# still belong to the same area (an edited object is rarely even inside).
AREA_SPREAD_LIMIT = 3.0
AREA_MIN_RATIO = 1.5
MAX_HOTSPOTS = 3
# If more than this share of cells stand out, nothing is "local": the whole
# image just has a high error level (common for PNGs and resized images).
WIDESPREAD_SHARE = 0.30


class Hotspot(BaseModel):
    """One area with an unusual error level."""

    x: float        # centre, 0 = left edge, 1 = right edge
    y: float        # centre, 0 = top, 1 = bottom
    strength: float # how many "spreads" above typical (higher = stands out more)


class ElaResult(BaseModel):
    """What Error Level Analysis found."""

    applicable: bool = False         # False if the image could not be analysed
    source_format: str | None = None # "JPEG", "PNG", ...
    resave_quality: int = RESAVE_QUALITY
    analysed_width: int | None = None
    analysed_height: int | None = None
    downscaled: bool = False         # True if scaled down to save memory
    max_error: float | None = None   # biggest change of any pixel (0-255)
    mean_error: float | None = None  # average change over the whole image
    # The ELA picture as "data:image/webp;base64,..." (browser can show it as-is).
    image: str | None = None
    hotspots: list[Hotspot] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    # Cell-by-cell 0-1 map for the forensic heatmap. Server-only (exclude=True):
    # not in the API response, the OpenAPI types or the JSON report.
    grid: SuspicionGrid | None = Field(default=None, exclude=True)


def _preview_data_url(error_rgb: np.ndarray, max_error: float) -> str:
    """Stretch the error so the strongest change is full brightness, shrink
    it to at most 900 px, and encode it as a PNG data URL."""
    scale = 255.0 / max_error if max_error > 0 else 1.0
    picture = Image.fromarray(np.clip(error_rgb * scale, 0, 255).astype(np.uint8), "RGB")
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    return webp_data_url(picture)


def _find_hotspots(error: np.ndarray) -> tuple[list[Hotspot], float, SuspicionGrid | None]:
    """Split the error map into a grid, find cells that stand out, and
    return up to 3 separate hotspots, the share of standing-out cells and
    the whole grid as 0-1 suspicion scores (None if the image is too small)."""
    height, width = error.shape
    # About 24 cells across the short side, as a multiple of 8 pixels
    # (JPEG works in 8x8 blocks, so cells line up with them).
    cell = max(8, (min(height, width) // 24) // 8 * 8)
    rows, cols = height // cell, width // cell
    if rows < 3 or cols < 3:
        return [], 0.0, None  # too small to compare areas

    # Average error of each cell: reshape into (rows, cell, cols, cell) blocks.
    cells = error[: rows * cell, : cols * cell].reshape(rows, cell, cols, cell).mean(axis=(1, 3))

    typical = float(np.median(cells))
    spread = float(np.median(np.abs(cells - typical))) * 1.4826 + 1e-6
    strength = (cells - typical) / spread
    standing_out = (
        (strength > HOTSPOT_SPREAD_LIMIT)
        & (cells > typical * HOTSPOT_MIN_RATIO)
        & (cells > HOTSPOT_MIN_LEVEL)
    )
    share = float(standing_out.mean())

    # The heatmap grid: 0 at "somewhat raised" or below, rising in a
    # straight line to 1 at "standing out". Two ramps, the lower counts:
    # spreads above typical (AREA_ -> HOTSPOT_SPREAD_LIMIT) and times the
    # typical level (AREA_ -> HOTSPOT_MIN_RATIO). Tiny numbers stay 0.
    spread_ramp = (strength - AREA_SPREAD_LIMIT) / (HOTSPOT_SPREAD_LIMIT - AREA_SPREAD_LIMIT)
    ratio = cells / max(typical, 1e-6)
    ratio_ramp = (ratio - AREA_MIN_RATIO) / (HOTSPOT_MIN_RATIO - AREA_MIN_RATIO)
    ramp = np.minimum(spread_ramp, ratio_ramp)       # 1 only when BOTH parts are met
    grid = make_grid(
        np.where(cells > HOTSPOT_MIN_LEVEL, ramp, 0.0),
        covered_width=cols * cell / width,
        covered_height=rows * cell / height,
    )

    # Group cells into areas, so one pasted object gives ONE hotspot, not ten.
    # Two levels ("hysteresis"): an area must CONTAIN a standing-out cell, and
    # it grows through neighbouring cells that are at least somewhat raised.
    # This is a simple "flood fill": start at a cell, keep adding neighbours.
    raised = (
        (strength > AREA_SPREAD_LIMIT)
        & (cells > typical * AREA_MIN_RATIO)
        & (cells > HOTSPOT_MIN_LEVEL)
    ) | standing_out
    seen = np.zeros_like(raised)
    groups: list[list[tuple[int, int]]] = []
    for start_r, start_c in zip(*np.nonzero(standing_out)):
        if seen[start_r, start_c]:
            continue
        group, queue = [], [(int(start_r), int(start_c))]
        seen[start_r, start_c] = True
        while queue:
            r, c = queue.pop()
            group.append((r, c))
            # the 8 neighbours around (r, c), plus one cell further to bridge
            # a single quiet cell inside an edited area
            for nr in range(max(0, r - 2), min(rows, r + 3)):
                for nc in range(max(0, c - 2), min(cols, c + 3)):
                    if raised[nr, nc] and not seen[nr, nc]:
                        seen[nr, nc] = True
                        queue.append((nr, nc))
        groups.append(group)

    # Strongest areas first; each area's centre is weighted by how strongly
    # each of its cells stands out.
    groups.sort(key=lambda g: max(strength[r, c] for r, c in g), reverse=True)
    hotspots: list[Hotspot] = []
    for group in groups[:MAX_HOTSPOTS]:
        weights = np.array([strength[r, c] for r, c in group])
        centre_r = float(np.average([r for r, _ in group], weights=weights))
        centre_c = float(np.average([c for _, c in group], weights=weights))
        hotspots.append(Hotspot(
            x=round((centre_c + 0.5) * cell / width, 4),
            y=round((centre_r + 0.5) * cell / height, 4),
            strength=round(float(weights.max()), 1),
        ))
    return hotspots, share, grid


def analyze_ela(data: bytes) -> ElaResult:
    """Run Error Level Analysis on an image already checked by the security gate."""
    result = ElaResult()

    try:
        with Image.open(io.BytesIO(data)) as img:
            result.source_format = img.format
            # Turn the picture the way the browser shows it (phones store a
            # "rotate me" flag), so marker positions line up with the preview.
            original = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        return result  # unreadable: ELA does not apply

    # Keep memory bounded on huge images.
    if original.width * original.height > MAX_ANALYSIS_PIXELS:
        factor = (MAX_ANALYSIS_PIXELS / (original.width * original.height)) ** 0.5
        original = original.resize((int(original.width * factor), int(original.height * factor)))
        result.downscaled = True

    # Re-save at a known quality and read it back.
    buffer = io.BytesIO()
    original.save(buffer, "JPEG", quality=RESAVE_QUALITY)
    buffer.seek(0)
    with Image.open(buffer) as resaved_img:
        resaved = resaved_img.convert("RGB")

    # How much did each pixel change? int16 so negative differences fit.
    before = np.asarray(original, dtype=np.int16)
    after = np.asarray(resaved, dtype=np.int16)
    error_rgb = np.abs(before - after).astype(np.float32)  # per colour channel
    error = error_rgb.max(axis=2)                           # strongest channel

    result.applicable = True
    result.analysed_width, result.analysed_height = original.width, original.height
    result.max_error = round(float(error.max()), 2)
    result.mean_error = round(float(error.mean()), 3)
    result.image = _preview_data_url(error_rgb, result.max_error)

    hotspots, share, grid = _find_hotspots(error)
    widespread = share > WIDESPREAD_SHARE
    # A "hotspot" only means something when the rest of the image is calm.
    # The same goes for the heatmap grid.
    result.hotspots = [] if widespread else hotspots
    result.grid = None if widespread else grid

    # ---- Findings ----
    caveat = (
        " ELA is a hint, not proof: sharp edges, text and fine texture can light up too, so "
        "compare this area with similar edges elsewhere in the photo."
    )

    if result.source_format != "JPEG":
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Error level analysis is less reliable on this file type",
            detail=(
                f"This is a {result.source_format or 'non-JPEG'} file. ELA works best on JPEG photos, "
                "so treat its picture with extra care here."
            ),
        ))

    if not result.hotspots:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title=(
                "Error level is high across the whole image" if widespread
                else "No area stands out in error level analysis"
            ),
            detail=(
                "Most of the image changed a lot when re-saved, so no single area stands out. This is "
                "common for resized, screenshotted or non-JPEG images."
                if widespread else
                "Re-saving changed all parts of the image by a similar amount. That is what an "
                "unedited photo usually looks like, but it does not rule out careful edits."
            ),
        ))
    else:
        for number, spot in enumerate(result.hotspots, start=1):
            result.findings.append(Finding(
                tool=TOOL,
                severity=Severity.LOW,  # a hint only: edges can trigger it too
                title="Area with an unusual error level" + (f" ({number})" if len(result.hotspots) > 1 else ""),
                detail=(
                    "When re-saved, this area changed much more than the rest of the photo. Pasted-in "
                    "objects and retouched spots often behave like this." + caveat
                ),
                evidence={
                    "marker": {"x": spot.x, "y": spot.y},  # puts the saffron tag on the image
                    "strength": spot.strength,
                },
            ))

    if result.downscaled:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Image was scaled down for error level analysis",
            detail="It is very large, so it was reduced to 16 megapixels first. This weakens ELA a little.",
        ))

    return result
