"""
thumbnail.py  -  Phase 3 tool: does the EXIF thumbnail match the picture?

WHAT IT DOES:
    Cameras and phones store a tiny preview of the photo (about 160 x 120
    pixels) inside the EXIF block, the "thumbnail". It is made at the moment
    the photo is taken.

    `analyze_thumbnail(data)` takes that thumbnail out, shrinks the real
    picture to the same size, and compares the two:

        whole picture different   -> HIGH  "Thumbnail shows a different picture"
        one area different        -> HIGH  "Thumbnail differs in one area"  (+ marker)
        different shape           -> MEDIUM "Picture was cropped after it was taken"
        colours / brightness only -> LOW   "Colours or brightness were changed"
        same                      -> INFO  "Thumbnail matches the picture"

WHY IT MATTERS FOR FORENSICS:
    Many editors change the picture but leave the old EXIF block, thumbnail
    included, untouched. The thumbnail then still shows the photo as it was
    BEFORE the edit: the removed person is still there, the pasted object is
    not. This is one of the strongest, easiest-to-explain signs of editing,
    and you can see it with your own eyes (the website shows both).

HOW THE COMPARISON WORKS:
    1. Both pictures are turned the same way (phones store a "rotate me"
       flag; the thumbnail is stored unturned like the main picture).
    2. Thumbnails of wide photos often have black bars (a 16:9 photo in a
       4:3 thumbnail). Those bars are trimmed off before comparing.
    3. Both are made grey, the same size, and softly blurred (the thumbnail
       was shrunk by the camera's own method, so tiny details never match).
    4. Measures:
         mean difference   average brightness gap per pixel (0-255)
         correlation       do light and dark parts line up? (1 = same picture)
         area difference   the picture is cut into a 6 x 6 grid; one cell
                           far worse than the others means a LOCAL edit

SAFETY:
    The thumbnail is untrusted image data. It is size-limited before it is
    decoded, read inside try/except, and only ever re-encoded as a fresh PNG
    for the browser (never passed on as-is).
"""

import base64
import io

import exifread
import numpy as np
from PIL import Image, ImageFilter
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "thumbnail"

MAX_THUMBNAIL_BYTES = 512 * 1024   # real thumbnails are a few KB
MAX_THUMBNAIL_PIXELS = 1_000_000   # and a few thousand pixels
GRID = 8                           # cells per side for the local check

# Thresholds (grey levels 0-255 unless said otherwise).
DIFFERENT_CORRELATION = 0.85       # below: not the same picture
DIFFERENT_MEAN = 35.0              # used only for flat pictures with no correlation
LOCAL_CELL_MIN = 10.0              # a cell this different (after evening out brightness) ...
LOCAL_CELL_RATIO = 4.0             # ... and this many times the typical cell
WIDESPREAD_SHARE = 0.30            # more cells than this differ: whole picture, not one area
REST_CORRELATION = 0.95            # outside the differing areas, a local edit still matches this well
COLOUR_MEAN = 12.0                 # above (but same picture): colours changed
ASPECT_TOLERANCE = 0.04            # 4 %: rounding in small thumbnails
BAR_LEVEL = 18                     # rows/columns darker than this are bars

# EXIF orientation -> how to turn the picture upright.
_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


class ThumbnailResult(BaseModel):
    """What the thumbnail check found."""

    has_thumbnail: bool = False
    compared: bool = False                # False if it could not be compared
    width: int | None = None              # thumbnail size, as stored
    height: int | None = None
    # The thumbnail (turned upright) as "data:image/png;base64,...".
    image: str | None = None
    letterboxed: bool = False             # black bars were trimmed off
    aspect_matches: bool | None = None    # same shape as the picture?
    mean_difference: float | None = None  # 0-255, lower = more alike
    correlation: float | None = None      # -1..1, 1 = same picture
    worst_area_difference: float | None = None
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _extract(data: bytes) -> bytes | None:
    """The thumbnail's JPEG bytes from the EXIF block, or None."""
    try:
        tags = exifread.process_file(io.BytesIO(data), details=False, extract_thumbnail=True)
    except Exception:
        return None
    thumb = tags.get("JPEGThumbnail")
    if not isinstance(thumb, (bytes, bytearray)) or not thumb or len(thumb) > MAX_THUMBNAIL_BYTES:
        return None
    return bytes(thumb)


def _trim_bars(img: Image.Image) -> tuple[Image.Image, bool]:
    """Cut near-black bars off the edges (letterbox / pillarbox)."""
    grey = np.asarray(img.convert("L"), dtype=np.float32)
    rows = np.where(grey.mean(axis=1) > BAR_LEVEL)[0]
    cols = np.where(grey.mean(axis=0) > BAR_LEVEL)[0]
    if rows.size == 0 or cols.size == 0:
        return img, False
    top, bottom, left, right = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    if (top, bottom, left, right) == (0, grey.shape[0], 0, grey.shape[1]):
        return img, False
    return img.crop((int(left), int(top), int(right), int(bottom))), True


def _prepare(img: Image.Image, size: tuple[int, int], mode: str = "L") -> np.ndarray:
    """Grey ("L") or colour ("RGB"), resized with averaging, softly
    blurred: ready to compare."""
    resample = Image.Resampling.BOX if img.width > size[0] else Image.Resampling.BILINEAR
    small = img.convert(mode).resize(size, resample)
    return np.asarray(small.filter(ImageFilter.GaussianBlur(1)), dtype=np.float32)


def _local_difference(thumb: Image.Image, main: Image.Image, size: tuple[int, int]) -> np.ndarray:
    """Per-pixel difference for the LOCAL check, in colour: blue paint over a
    brown wall can have the same grey level, but not the same colour. Each
    colour channel is evened out on its own first."""
    a, b = _prepare(thumb, size, "RGB"), _prepare(main, size, "RGB")
    channels = [np.abs(_even_out(b[..., i], a[..., i]) - a[..., i]) for i in range(3)]
    return np.mean(channels, axis=0)


def _even_out(b: np.ndarray, like: np.ndarray) -> np.ndarray:
    """Give `b` the same brightness distribution as `like` ("histogram
    matching"), so an exposure fix, a curve or a filter does not look like a
    local edit. It only reorders levels: the 10 % darkest pixels of `b` get
    the levels of the 10 % darkest of `like`, and so on. Pixels with the same
    level stay equal, so a pasted object still stands out."""
    levels, inverse, counts = np.unique(b.ravel(), return_inverse=True, return_counts=True)
    if levels.size < 2:
        return b
    target = np.sort(like.ravel())
    # Middle rank of each level in b, read off the same rank in `like`.
    middle = np.cumsum(counts) - counts / 2.0
    position = np.clip((middle / b.size * target.size).astype(int), 0, target.size - 1)
    return target[position][inverse].reshape(b.shape)


def _best_window(thumb: Image.Image, main: Image.Image) -> Image.Image:
    """The picture was cropped, so the thumbnail shows MORE than the picture.
    Slide a window with the picture's shape across the thumbnail and return
    the part that matches best (crops are rarely centred)."""
    tw, th = thumb.size
    aspect = main.width / main.height
    if aspect < tw / th:   # picture is narrower: slide left-right
        w, h = max(8, round(th * aspect)), th
        spots = [(x, 0) for x in range(0, tw - w + 1)]
    else:                  # picture is wider: slide up-down
        w, h = tw, max(8, round(tw / aspect))
        spots = [(0, y) for y in range(0, th - h + 1)]
    target = _prepare(main, (w, h))
    best, best_score = thumb, float("inf")
    for x, y in spots:
        window = thumb.crop((x, y, x + w, y + h))
        score = float(np.abs(_even_out(_prepare(window, (w, h)), target) - target).mean())
        if score < best_score:
            best, best_score = window, score
    return best


def _data_url(img: Image.Image) -> str:
    buffer = io.BytesIO()
    img.convert("RGB").save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_thumbnail(data: bytes) -> ThumbnailResult:
    """Compare the EXIF thumbnail with the picture itself."""
    result = ThumbnailResult()

    thumb_bytes = _extract(data)
    if thumb_bytes is None:
        return result  # no thumbnail: nothing to compare (not suspicious on its own)

    try:
        with Image.open(io.BytesIO(thumb_bytes)) as raw_thumb:
            if raw_thumb.width * raw_thumb.height > MAX_THUMBNAIL_PIXELS:
                return result
            thumb = raw_thumb.convert("RGB")
        with Image.open(io.BytesIO(data)) as raw_main:
            orientation = raw_main.getexif().get(0x0112, 1)
            main = raw_main.convert("RGB")
            # Keep memory small: the comparison only needs a few hundred pixels.
            main.thumbnail((1024, 1024))
    except Exception:
        return result

    result.has_thumbnail = True
    result.width, result.height = thumb.width, thumb.height

    # 1. Turn both upright the same way.
    if orientation in _TRANSPOSE:
        thumb = thumb.transpose(_TRANSPOSE[orientation])
        main = main.transpose(_TRANSPOSE[orientation])
    result.image = _data_url(thumb)

    # 2. Same shape? Trim black bars first if the shapes differ.
    main_aspect = main.width / main.height
    if abs(thumb.width / thumb.height - main_aspect) / main_aspect > ASPECT_TOLERANCE:
        thumb, result.letterboxed = _trim_bars(thumb)
    if thumb.width < 8 or thumb.height < 8:
        return result
    aspect_gap = abs(thumb.width / thumb.height - main_aspect) / main_aspect
    result.aspect_matches = aspect_gap <= ASPECT_TOLERANCE

    # 3. If the shapes differ, the picture was cropped: find the part of the
    #    thumbnail it was cropped from. Then: same size, grey, blurred.
    if not result.aspect_matches:
        thumb = _best_window(thumb, main)
    size = (thumb.width, thumb.height)
    a, b = _prepare(thumb, size), _prepare(main, size)

    # 4. Measures.
    #    mean difference: as stored (so a brightness change shows up here)
    #    local check: after evening out brightness/contrast (so it does not)
    result.mean_difference = round(float(np.abs(a - b).mean()), 2)
    if a.std() > 2 and b.std() > 2:
        result.correlation = round(float(np.corrcoef(a.ravel(), b.ravel())[0, 1]), 3)
    diff = _local_difference(thumb, main, size)
    rows, cols = a.shape[0] // GRID, a.shape[1] // GRID
    if rows < 2 or cols < 2:
        return result
    cells = diff[: rows * GRID, : cols * GRID].reshape(GRID, rows, GRID, cols).mean(axis=(1, 3))
    worst = np.unravel_index(int(np.argmax(cells)), cells.shape)
    result.worst_area_difference = round(float(cells[worst]), 2)
    typical = float(np.median(cells))
    result.compared = True

    standing_out = (cells > LOCAL_CELL_MIN) & (cells > typical * LOCAL_CELL_RATIO)
    local = bool(standing_out.any()) and float(standing_out.mean()) <= WIDESPREAD_SHARE

    # A big local edit (a removed house) lowers the likeness of the WHOLE
    # picture too, like a different picture does. To tell them apart, check
    # the rest: outside the differing areas, a local edit still matches
    # almost perfectly; a different picture does not.
    if local and result.correlation is not None and result.correlation < DIFFERENT_CORRELATION:
        keep = np.kron(~standing_out, np.ones((rows, cols), dtype=bool))
        rest_a, rest_b = a[: rows * GRID, : cols * GRID][keep], b[: rows * GRID, : cols * GRID][keep]
        rest_ok = rest_a.std() > 2 and rest_b.std() > 2 and float(np.corrcoef(rest_a, rest_b)[0, 1]) >= REST_CORRELATION
        local = rest_ok

    different = not local and (
        (result.correlation is not None and result.correlation < DIFFERENT_CORRELATION)
        or (result.correlation is None and result.mean_difference > DIFFERENT_MEAN)
        or float(standing_out.mean()) > WIDESPREAD_SHARE
    )

    # ---- Findings ----
    if different:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.HIGH,
            title="Thumbnail shows a different picture",
            detail=(
                "The small preview the camera stored inside the photo does not match the picture you "
                "see. Editors often change the picture but keep the old preview, so it still shows the "
                "photo as it was before. Compare the two side by side in the Thumbnail tab."
            ),
            evidence={"mean_difference": result.mean_difference, "correlation": result.correlation},
        ))
    elif local:
        r, c = worst
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.HIGH,
            title="Thumbnail differs in one area",
            detail=(
                "The stored preview matches the picture everywhere except one area, marked on the image. "
                "Something there was probably added, removed or changed after the photo was taken, "
                "while the old preview was kept."
            ),
            evidence={
                "marker": {"x": round((int(c) + 0.5) / GRID, 4), "y": round((int(r) + 0.5) / GRID, 4)},
                "area_difference": result.worst_area_difference,
                "typical_difference": round(typical, 2),
            },
        ))
    elif not result.aspect_matches:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.MEDIUM,
            title="Picture was cropped after it was taken",
            detail=(
                "The stored preview has a different shape from the picture, so part of the photo was cut "
                "away after the camera saved it. Cropping is a common, harmless edit, but it can also "
                "remove context."
            ),
            evidence={"thumbnail": f"{thumb.width}x{thumb.height}", "picture_aspect": round(main_aspect, 3)},
        ))
    elif result.mean_difference > COLOUR_MEAN:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Colours or brightness were changed",
            detail=(
                "The preview shows the same picture, but lighter, darker or in different colours. "
                "A filter or exposure fix was applied after the photo was taken."
            ),
            evidence={"mean_difference": result.mean_difference},
        ))
    else:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Thumbnail matches the picture",
            detail="The small preview stored by the camera shows the same picture, so it was not changed in a way the preview reveals.",
            evidence={"mean_difference": result.mean_difference, "correlation": result.correlation},
        ))

    return result
