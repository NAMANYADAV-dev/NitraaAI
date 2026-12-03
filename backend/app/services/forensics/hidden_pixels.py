"""
hidden_pixels.py  -  Phase 2 tool: find pictures hidden under transparent pixels.

WHAT IT DOES:
    `analyze_hidden_pixels(data)` checks images that have transparency
    (PNG, WebP, GIF, TIFF with an "alpha" channel) and returns a
    HiddenPixelsResult with:
        - how much of the image is fully transparent
        - whether those invisible pixels still hold a picture
        - a "revealed" version of the image with all transparency removed,
          so you can SEE what was hidden (PNG data URL for the browser)
        - a marker on the area where hidden content was found

HOW THE TRICK WORKS:
    Every pixel stores colour (red, green, blue) AND alpha (how see-through
    it is: 0 = invisible, 255 = solid). A fully transparent pixel is never
    shown, but its colour values are still saved in the file. Normal apps
    fill invisible pixels with one plain colour (usually black or white).
    Someone hiding something can instead keep a whole picture or text in
    those colour values: invisible in every viewer, but there for anyone who
    knows to switch the transparency off. That is exactly what we do.

WHAT IT DOES NOT DO:
    JPEGs have no transparency, so the tool simply does not apply to them.
    Hiding data in the lowest bits of VISIBLE pixels (steganography) is a
    different trick, checked in Phase 4.
"""

import base64
import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "hidden-pixels"

MAX_ANALYSIS_PIXELS = 16_000_000  # bigger images are scaled down first
PREVIEW_MAX_SIDE = 900            # the "revealed" picture sent to the browser
MAX_SAMPLES = 200_000             # pixels sampled when counting colours (speed)

# Invisible pixels "hold content" when they use many different colours and
# those colours really vary. One plain fill colour is normal.
CONTENT_MIN_COLOURS = 16
CONTENT_MIN_SPREAD = 4.0          # standard deviation of the colour values
# A pixel counts as "different" from the plain fill when any channel differs
# by more than this (ignores tiny rounding noise).
DIFFERENT_BY = 8


class HiddenPixelsResult(BaseModel):
    """What the hidden-pixels tool found."""

    has_transparency: bool = False
    transparent_pixels: int = 0
    transparent_share: float = 0.0     # 0.0 - 1.0 of the image
    # The plain colour most invisible pixels use, e.g. [0, 0, 0] (black).
    fill_colour: list[int] | None = None
    distinct_colours: int = 0          # different colours seen under transparency
    hidden_content: bool = False
    # The whole image with transparency switched off, as a PNG data URL.
    revealed_image: str | None = None
    # The "hidden-pixel view", made for EVERY image (see _pixel_map below):
    # visible pixels faded over a checkerboard, invisible pixels at full colour.
    pixel_map: str | None = None
    findings: list[Finding] = Field(default_factory=list)


# Two greys for the checkerboard that means "this is see-through".
CHECKER_LIGHT, CHECKER_DARK, CHECKER_SIZE = 200, 178, 12
# How strongly VISIBLE pixels show in the hidden-pixel view (0 = not at all).
VISIBLE_STRENGTH = 0.25


def _pixel_map(rgba: Image.Image) -> str:
    """The hidden-pixel view, as a PNG data URL (at most 900 px).

    Every pixel is drawn over a grey checkerboard:
      - VISIBLE pixels (any opacity) at only 25% strength, so the normal
        picture becomes a faint ghost
      - fully INVISIBLE pixels (alpha 0) at 100% strength, with the colour
        they secretly store
    So anything hidden jumps out as solid colour, and an image with nothing
    hidden (like every JPEG) looks like a faint ghost on the checkerboard.
    """
    small = rgba.copy()
    # NEAREST keeps exact values: blending would mix hidden and visible pixels.
    small.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE), Image.Resampling.NEAREST)
    pixels = np.asarray(small).astype(np.float32)
    rgb, alpha = pixels[..., :3], pixels[..., 3]

    height, width = alpha.shape
    yy, xx = np.mgrid[0:height, 0:width]
    checker = np.where(((yy // CHECKER_SIZE) + (xx // CHECKER_SIZE)) % 2 == 0, CHECKER_LIGHT, CHECKER_DARK)
    checker = np.repeat(checker[..., None], 3, axis=2).astype(np.float32)

    strength = np.where(alpha == 0, 1.0, VISIBLE_STRENGTH)[..., None]
    view = checker * (1 - strength) + rgb * strength
    return _data_url(np.clip(view, 0, 255).astype(np.uint8))


def _data_url(rgb: np.ndarray) -> str:
    """Encode an RGB array as a small PNG data URL (at most 900 px)."""
    picture = Image.fromarray(rgb, "RGB")
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE), Image.Resampling.NEAREST)
    buffer = io.BytesIO()
    picture.save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def analyze_hidden_pixels(data: bytes) -> HiddenPixelsResult:
    """Look for content stored in fully transparent pixels."""
    result = HiddenPixelsResult()

    try:
        with Image.open(io.BytesIO(data)) as img:
            # Only images with an alpha channel (or a "transparent colour"
            # in their palette) can hide anything this way.
            transparent_kind = img.mode in ("RGBA", "LA", "PA", "RGBa", "La") or "transparency" in img.info
            # Turn it the way the browser shows it, so markers line up.
            # (Images without transparency become fully solid RGBA.)
            rgba = ImageOps.exif_transpose(img).convert("RGBA")
    except Exception:
        return result

    # Keep memory bounded. NEAREST keeps exact pixel values (no blending),
    # which matters here: blending would mix hidden and visible colours.
    if rgba.width * rgba.height > MAX_ANALYSIS_PIXELS:
        factor = (MAX_ANALYSIS_PIXELS / (rgba.width * rgba.height)) ** 0.5
        rgba = rgba.resize((int(rgba.width * factor), int(rgba.height * factor)), Image.Resampling.NEAREST)

    # The hidden-pixel view is made for every image, so the user can always
    # SEE the answer, not only read it.
    result.pixel_map = _pixel_map(rgba)
    if not transparent_kind:
        return result

    pixels = np.asarray(rgba)              # shape: height x width x 4
    rgb, alpha = pixels[..., :3], pixels[..., 3]
    invisible = alpha == 0                  # True where the pixel is fully transparent

    result.has_transparency = True
    result.transparent_pixels = int(invisible.sum())
    result.transparent_share = round(result.transparent_pixels / invisible.size, 4)
    if result.transparent_pixels == 0:
        return result  # has an alpha channel, but nothing is fully invisible

    # ---- What colours do the invisible pixels hold? ----
    hidden_rgb = rgb[invisible]             # list of [r, g, b] for invisible pixels
    if len(hidden_rgb) > MAX_SAMPLES:       # sample evenly for speed
        hidden_rgb = hidden_rgb[:: len(hidden_rgb) // MAX_SAMPLES]
    colours, counts = np.unique(hidden_rgb, axis=0, return_counts=True)
    fill = colours[counts.argmax()]         # the most common colour = the "fill"
    result.fill_colour = [int(v) for v in fill]
    result.distinct_colours = int(len(colours))
    spread = float(hidden_rgb.std())

    result.hidden_content = (
        result.distinct_colours >= CONTENT_MIN_COLOURS and spread >= CONTENT_MIN_SPREAD
    )

    # ---- Findings ----
    percent = f"{result.transparent_share * 100:.1f}%"
    if not result.hidden_content:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Transparent areas hold nothing hidden",
            detail=(
                f"{percent} of the image is fully transparent, and those invisible pixels are filled "
                "with one plain colour, as normal apps do."
            ),
            evidence={"transparent_share": result.transparent_share, "fill_colour": result.fill_colour},
        ))
        return result

    # Where is the hidden content? Invisible pixels whose colour clearly
    # differs from the plain fill. Its bounding box centre becomes the marker.
    differs = invisible & (np.abs(rgb.astype(np.int16) - fill.astype(np.int16)).max(axis=2) > DIFFERENT_BY)
    rows, cols = np.nonzero(differs)
    marker = None
    if len(rows):
        height, width = invisible.shape
        marker = {
            "x": round(float((cols.min() + cols.max()) / 2 / width), 4),
            "y": round(float((rows.min() + rows.max()) / 2 / height), 4),
        }

    # The revealed picture: the same pixels, with transparency ignored.
    result.revealed_image = _data_url(np.ascontiguousarray(rgb))

    result.findings.append(Finding(
        tool=TOOL,
        severity=Severity.MEDIUM,
        title="Hidden picture under transparent pixels",
        detail=(
            f"{percent} of the image is invisible, but those pixels still hold "
            f"{result.distinct_colours:,}+ different colours instead of one plain fill. Normal apps do "
            "not leave content there, so something was kept or hidden in the invisible area. "
            "Switch transparency off (see the revealed image) to view it."
        ),
        evidence={
            **({"marker": marker} if marker else {}),
            "transparent_share": result.transparent_share,
            "distinct_colours": result.distinct_colours,
        },
    ))
    return result
