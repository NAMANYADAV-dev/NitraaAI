"""
pca.py  -  Phase 3 tool: PCA (principal component analysis) of the colours.

WHAT IT DOES:
    `analyze_pca(data)` returns a PcaResult with three grey pictures, one
    per "component", for the website slider, and one INFO note.

WHAT IT SHOWS:
    Every pixel is a point in colour space (red, green, blue). In a real
    photo these points lie mostly along one line - from dark to bright -
    because one camera, one light and one processing made them all.
    PCA finds that main line and the two directions across it:

        Component 1  the main line: almost the brightness picture.
        Component 2  the biggest colour change left over (e.g. warm/cool).
        Component 3  what is left after that: usually just fine noise.

    Components 2 and 3 hide the picture's content and keep the "colour
    fingerprint". An area pasted from another photo, recoloured, painted
    or retouched often had a slightly different camera, white balance or
    processing, so it shows up there as a patch of different grey, or
    with different texture, even when it is invisible in the photo.

    Mid-grey = the photo's average; lighter / darker = further from it
    in that direction.

WHY NO VERDICT:
    Strong colours, coloured lights and shadows also stand out in
    components 2 and 3, and there is no reliable way to tell those from an
    edit automatically. So this is a view to look at, like ELA and the
    luminance gradient: one INFO note, never counted in the score.

HOW IT WORKS:
    1. The photo is turned upright, made RGB and shrunk to at most 1600 px.
    2. The 3x3 colour covariance of all pixels is split into its
       eigenvectors (np.linalg.eigh) - the three components, biggest first.
    3. Every pixel's colour, minus the average, is projected onto each
       component; each picture is stretched so the 99.5th percentile of
       its distance from the average reaches black or white.
"""

import base64
import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "pca"

MAX_SIDE = 1600           # analysis size (longest side, pixels)
PREVIEW_MAX_SIDE = 900    # the pictures sent to the browser
STRETCH_PERCENTILE = 99.5 # this far from the average = black / white
# Colour left over after component 1 (standard deviation of components 2
# and 3 together, in 0-255 levels) below this = "little colour": grey, a
# single tint such as sepia, or very washed-out colour. A SHARE of variance
# does not work: JPEG adds ~1-2 levels of colour noise to sepia, and the
# share then depends on the photo's contrast. Measured on JPEGs: grey 0,
# sepia / warm tint 1.3-2.4 (any quality, contrast or noise), a very
# washed-out photo 1.8, a dull but coloured photo 4.0.
LITTLE_COLOUR = 3.0


class PcaComponent(BaseModel):
    """One principal component."""

    number: int                       # 1, 2 or 3
    variance_share: float             # share of all colour variation (0-1)
    axis: list[float]                 # direction in (R, G, B), unit length
    image: str | None = None          # "data:image/png;base64,..." grey picture


class PcaResult(BaseModel):
    """What the PCA tool made."""

    applicable: bool = False
    analysed_width: int | None = None
    analysed_height: int | None = None
    downscaled: bool = False
    # Average colour (R, G, B), 0-255: shows as mid-grey in every picture.
    mean_colour: list[float] | None = None
    # Colour left over after component 1, in 0-255 levels (see LITTLE_COLOUR).
    colour_left: float | None = None
    # True when colour_left < LITTLE_COLOUR (grey, one tint, washed out):
    # components 2 and 3 then show mostly noise.
    grey_like: bool = False
    components: list[PcaComponent] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _components(pixels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mean colour, variances (biggest first) and unit axes (rows) of N x 3 pixels."""
    mean = pixels.mean(axis=0)
    covariance = np.cov(pixels - mean, rowvar=False)
    variances, vectors = np.linalg.eigh(covariance)          # ascending
    order = np.argsort(variances)[::-1]
    variances, axes = np.clip(variances[order], 0, None), vectors[:, order].T
    # Eigenvectors have no fixed sign. Make each one point mostly towards
    # "more" of its largest channel, so component 1 = brighter is lighter
    # (otherwise the brightness picture could come out as a negative).
    for k in range(3):
        if axes[k][np.argmax(np.abs(axes[k]))] < 0:
            axes[k] = -axes[k]
    return mean, variances, axes


def _stretch(projection: np.ndarray) -> np.ndarray:
    """Distance from the average -> grey: 128 = average, 0 / 255 = far off."""
    reach = float(np.percentile(np.abs(projection), STRETCH_PERCENTILE))
    grey = 128 + 127 * projection / max(reach, 1e-6)
    return np.clip(grey, 0, 255).round().astype(np.uint8)


def _data_url(grey: np.ndarray) -> str:
    picture = Image.fromarray(grey, "L")
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    buffer = io.BytesIO()
    picture.save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_pca(data: bytes) -> PcaResult:
    """Split the photo's colours into three components and picture each one."""
    result = PcaResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            picture = ImageOps.exif_transpose(img).convert("RGB")   # upright, to line up in the slider
    except Exception:
        return result
    if min(picture.size) < 32:
        return result

    scale = min(1.0, MAX_SIDE / max(picture.size))
    if scale < 1.0:
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.Resampling.BOX)
        result.downscaled = True
    rgb = np.asarray(picture, dtype=np.float64)
    height, width = rgb.shape[:2]
    result.applicable = True
    result.analysed_width, result.analysed_height = width, height

    pixels = rgb.reshape(-1, 3)
    mean, variances, axes = _components(pixels)
    total = float(variances.sum())
    result.mean_colour = [round(float(c), 1) for c in mean]

    if total < 1e-6:                                    # one flat colour: nothing to show
        result.findings.append(Finding(
            tool=TOOL, severity=Severity.INFO, title="Colour components not useful",
            detail="The image is a single flat colour, so there is nothing to split into components.",
        ))
        return result

    centred = pixels - mean
    for k in range(3):
        projection = (centred @ axes[k]).reshape(height, width)
        result.components.append(PcaComponent(
            number=k + 1,
            variance_share=round(float(variances[k]) / total, 5),
            axis=[round(float(v), 4) for v in axes[k]],
            image=_data_url(_stretch(projection)),
        ))

    colour_left = float(np.sqrt(variances[1] + variances[2]))
    result.colour_left = round(colour_left, 2)
    result.grey_like = colour_left < LITTLE_COLOUR
    result.findings.append(Finding(
        tool=TOOL,
        severity=Severity.INFO,
        title="Colour components ready",
        detail=(
            "The PCA tab splits the photo's colours into three components. Component 1 is close to brightness; "
            "components 2 and 3 hide the content and keep the colour “fingerprint”, where a pasted, "
            "recoloured or retouched area can show as a patch that does not match. This view is for looking only; "
            "it does not count towards the verdict."
            if not result.grey_like else
            "This image has almost no colour variation (it is grey, a single tint such as sepia, or very "
            "washed out), so components 2 and 3 show mostly noise. Component 1 is just the brightness."
        ),
    ))
    return result
