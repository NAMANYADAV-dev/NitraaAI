"""
luminance_gradient.py  -  Phase 3 tool: luminance gradient (a view of which
way the light falls across the photo).

WHAT IT DOES:
    `analyze_luminance_gradient(data)` returns a LuminanceGradientResult
    with a "gradient picture" for the website slider, and one INFO note.

WHAT IT SHOWS:
    At every pixel, brightness slopes in some direction (it gets brighter
    towards the light). The picture paints that slope:
        COLOUR     = the direction brightness rises (see the colour wheel
                     on the website: red = towards the right, and so on)
        BRIGHTNESS = how steep the slope is (flat areas stay dark)
    On real objects lit by the same light, the rounded parts and edges
    show a consistent colour pattern. An object pasted from another photo
    was usually lit from somewhere else, so its curves can show the
    "wrong" colours compared with everything around it.

    It also shows texture: a patch that is suspiciously flat and dark
    inside a detailed area (smoothed over, painted, pasted from a cleaner
    picture) stands out.

WHY NO VERDICT:
    Telling the light direction automatically is not reliable: shapes,
    shadows, reflections and several light sources all change the slopes.
    So this tool gives NO finding that counts towards the score - only the
    picture, for a person to look at, like the ELA picture.

HOW IT WORKS:
    1. The photo is turned upright, made grey and shrunk to at most
       1600 px (gradients are about shapes, not single pixels).
    2. A light blur removes JPEG noise, which would paint everything.
    3. Sobel filters measure the slope left-right (gx) and up-down (gy).
    4. Direction = angle of (gx, gy) -> hue; steepness -> brightness,
       scaled so the steepest 1 % is full brightness.
"""

import base64
import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "gradient"

MAX_SIDE = 1600           # analysis size (longest side, pixels)
PREVIEW_MAX_SIDE = 900    # the picture sent to the browser
BLUR = 1                  # light blur (box radius, applied twice)
BRIGHT_PERCENTILE = 99    # this percentile of steepness = full brightness
CONTRAST = 0.6            # < 1 lifts gentle slopes so shapes stay visible
SATURATION = 0.85


class LuminanceGradientResult(BaseModel):
    """What the luminance gradient tool made."""

    applicable: bool = False
    analysed_width: int | None = None
    analysed_height: int | None = None
    downscaled: bool = False
    # Steepness that shows as full brightness (0-255 per pixel, after blur).
    full_strength: float | None = None
    # The gradient picture, "data:image/png;base64,...".
    image: str | None = None
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _blur(a: np.ndarray, radius: int) -> np.ndarray:
    """(2r+1) box mean done twice (close to a Gaussian); same size out."""
    size = 2 * radius + 1
    for _ in range(2):
        p = np.pad(a, radius, mode="edge")
        s = np.pad(p, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        a = (s[size:, size:] - s[:-size, size:] - s[size:, :-size] + s[:-size, :-size]) / (size * size)
    return a


def _sobel(grey: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Slope left->right (gx) and top->bottom (gy), same size as the input."""
    p = np.pad(grey, 1, mode="edge")
    gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2] + p[2:, :-2])
    gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:])
    return gx / 8, gy / 8


def _hsv_to_rgb(h: np.ndarray, s: float, v: np.ndarray) -> np.ndarray:
    """h in 0-1, s constant, v in 0-1 -> uint8 RGB."""
    i = np.floor(h * 6).astype(int) % 6
    f = h * 6 - np.floor(h * 6)
    p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    choices = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)]
    rgb = np.zeros(h.shape + (3,))
    for k, (r, g, b) in enumerate(choices):
        mask = i == k
        rgb[mask] = np.stack([r[mask], g[mask], b[mask]], axis=1)
    return (rgb * 255).round().astype(np.uint8)


def _data_url(rgb: np.ndarray) -> str:
    picture = Image.fromarray(rgb, "RGB")
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    buffer = io.BytesIO()
    picture.save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_luminance_gradient(data: bytes) -> LuminanceGradientResult:
    """Paint which way brightness slopes across the photo."""
    result = LuminanceGradientResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            picture = ImageOps.exif_transpose(img).convert("L")   # upright, so it lines up with the photo
    except Exception:
        return result
    if min(picture.size) < 32:
        return result

    scale = min(1.0, MAX_SIDE / max(picture.size))
    if scale < 1.0:
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.Resampling.BOX)
        result.downscaled = True
    grey = np.asarray(picture, dtype=np.float64)
    result.applicable = True
    result.analysed_height, result.analysed_width = grey.shape

    gx, gy = _sobel(_blur(grey, BLUR))
    strength = np.hypot(gx, gy)
    full = float(np.percentile(strength, BRIGHT_PERCENTILE))
    result.full_strength = round(full, 2)

    # Direction brightness RISES in, as an angle on screen (y grows downward,
    # so -gy makes "up" = up): 0 = right, 0.25 = up, 0.5 = left, 0.75 = down.
    hue = (np.arctan2(-gy, gx) / (2 * np.pi)) % 1.0
    level = np.clip(strength / max(full, 1e-6), 0, 1) ** CONTRAST
    result.image = _data_url(_hsv_to_rgb(hue, SATURATION, level))

    result.findings.append(Finding(
        tool=TOOL,
        severity=Severity.INFO,
        title="Light direction view ready",
        detail=(
            "The Gradient tab paints which way brightness rises across the photo. Compare the colours on the "
            "rounded edges of objects lit by the same light: an object whose colours point another way may have "
            "been pasted from another photo. This view is for looking only; it does not count towards the verdict."
            if full >= 1 else
            "The photo is almost flat, so the light direction view shows very little."
        ),
    ))
    return result
