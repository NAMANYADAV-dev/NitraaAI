"""
compare.py  -  compare two images: the same picture? what changed?

WHAT IT DOES:
    `compare_images(first, second)` answers, for two uploaded files:
      1. Are the FILES identical? (same SHA-256 = byte for byte the same)
      2. Are the PICTURES the same? The three perceptual fingerprints from
         perceptual_hash.py (pHash, dHash, aHash): a few bits apart = the
         same picture saved again, resized or lightly edited.
      3. WHERE do they differ? The second picture is scaled to the first's
         size and compared pixel by pixel. Small differences from saving
         again (JPEG noise) are ignored; what is left is drawn in saffron on
         a faded copy of the first picture (`difference_image`), and the
         changed areas are boxed (`areas`, fractions of the picture).
         Only when both have the same shape: a crop or stretch moves every
         pixel, so a pixel difference would only show noise.
      4. Side by side: size, type, JPEG quality, camera, date taken, the last
         app, from the tools that already exist.

    Nothing is sent anywhere. NumPy and Pillow only.
"""

import base64
import io
from collections import deque

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.services.forensics.jpeg_quality import analyze_jpeg_quality
from app.services.forensics.metadata import analyze_metadata
from app.services.forensics.perceptual_hash import (
    PROBABLY_SAME,
    SAME_PICTURE,
    PerceptualHashes,
    distance,
    perceptual_hashes,
)

WORK_SIDE = 1024          # the comparison is made at most this big (long side)
ASPECT_TOLERANCE = 0.02   # shapes within 2% count as the same shape
NOISE = 24                # a smoothed difference below this is saving noise
NOISE_MEDIANS = 4         # ... or below 4x the typical difference of this pair
NOISE_MAX = 48            # ... but the bar never rises above this
BLOCK = 16                # changed areas are found on a grid of 16x16 blocks
BLOCK_SHARE = 0.25        # a block is "changed" when a quarter of it changed
MAX_AREAS = 5
MIN_AREA_BLOCKS = 2       # a single changed block alone is ignored
# Same shape and at most this share changed = the same picture with parts
# changed, even when a big, bold edit moved the fingerprints far apart.
MOSTLY_UNCHANGED = 0.35
SMALL_SIDE = 400          # compared smaller than this: say small areas may be noise


class ImageFacts(BaseModel):
    """What the existing tools say about one of the two files."""

    width: int | None = None
    height: int | None = None
    format: str | None = None
    size_bytes: int = 0
    sha256: str = ""
    jpeg_quality: int | None = None
    camera: str | None = None
    taken_at: str | None = None
    software: str | None = None


class ChangedArea(BaseModel):
    """A changed area, as fractions (0-1) of the first picture."""

    x: float
    y: float
    w: float
    h: float


class CompareResult(BaseModel):
    identical_files: bool = False
    first: ImageFacts = Field(default_factory=ImageFacts)
    second: ImageFacts = Field(default_factory=ImageFacts)
    first_hashes: PerceptualHashes | None = None
    second_hashes: PerceptualHashes | None = None
    # Bits apart (0-64), per fingerprint. None when a picture could not be read.
    phash_distance: int | None = None
    dhash_distance: int | None = None
    ahash_distance: int | None = None
    relation: str = "unknown"           # identical / same / similar / different / unknown
    summary: str = ""                   # one plain sentence
    same_shape: bool = False
    # Share of the picture that changed beyond saving noise (0-1); None when
    # not compared pixel by pixel (different shapes).
    changed_share: float | None = None
    # Share of pixels that match within plain saving noise (fixed bar); this
    # one decides "the same picture with parts changed".
    matching_share: float | None = None
    areas: list[ChangedArea] = Field(default_factory=list)
    # The second picture scaled to the first's shape, to wipe against it.
    second_image: str | None = None     # "data:image/jpeg;base64,..."
    difference_image: str | None = None  # "data:image/png;base64,..."
    work_width: int = 0
    work_height: int = 0
    # A caution to show with the areas, e.g. when the pictures are small.
    note: str = ""


def _open(data: bytes) -> Image.Image | None:
    try:
        with Image.open(io.BytesIO(data)) as img:
            return ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        return None


def _facts(data: bytes, picture: Image.Image | None, size: int, sha256: str, fmt: str | None) -> ImageFacts:
    metadata = analyze_metadata(data)
    quality = analyze_jpeg_quality(data)
    camera = " ".join(part for part in (metadata.camera_make, metadata.camera_model) if part) or None
    return ImageFacts(
        width=picture.width if picture else None,
        height=picture.height if picture else None,
        format=fmt,
        size_bytes=size,
        sha256=sha256,
        jpeg_quality=quality.estimated_quality if quality.is_jpeg else None,
        camera=camera,
        taken_at=metadata.taken_at,
        software=metadata.software,
    )


def _data_url(picture: Image.Image, kind: str) -> str:
    buffer = io.BytesIO()
    if kind == "JPEG":
        picture.save(buffer, "JPEG", quality=90)
    else:
        picture.save(buffer, "PNG", optimize=True)
    mime = "image/jpeg" if kind == "JPEG" else "image/png"
    return f"data:{mime};base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _box_mean(values: np.ndarray) -> np.ndarray:
    """3x3 average (edges repeated) over the first two axes."""
    padded = np.pad(values, [(1, 1), (1, 1)] + [(0, 0)] * (values.ndim - 2), mode="edge")
    h, w = values.shape[:2]
    return sum(padded[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)) / 9.0


def _smooth(picture: Image.Image) -> np.ndarray:
    """Twice 3x3 averaged: JPEG blocks and resampling ripples fade, real
    changes (bigger than a few pixels) stay."""
    return _box_mean(_box_mean(np.asarray(picture, dtype=np.float32)))


def _areas(changed: np.ndarray) -> list[ChangedArea]:
    """Boxes around groups of changed blocks, biggest first."""
    h, w = changed.shape
    rows, cols = -(-h // BLOCK), -(-w // BLOCK)
    padded = np.zeros((rows * BLOCK, cols * BLOCK), dtype=bool)
    padded[:h, :w] = changed
    share = padded.reshape(rows, BLOCK, cols, BLOCK).mean(axis=(1, 3))
    grid = share >= BLOCK_SHARE

    seen = np.zeros_like(grid)
    groups: list[tuple[int, int, int, int, int]] = []   # blocks, top, left, bottom, right
    for r0, c0 in zip(*np.nonzero(grid), strict=True):
        if seen[r0, c0]:
            continue
        seen[r0, c0] = True
        queue = deque([(r0, c0)])
        top, left, bottom, right, count = r0, c0, r0, c0, 0
        while queue:
            r, c = queue.popleft()
            count += 1
            top, left, bottom, right = min(top, r), min(left, c), max(bottom, r), max(right, c)
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= nr < rows and 0 <= nc < cols and grid[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    queue.append((nr, nc))
        if count >= MIN_AREA_BLOCKS:
            groups.append((count, top, left, bottom, right))

    groups.sort(reverse=True)
    return [
        ChangedArea(
            x=round(left * BLOCK / w, 4),
            y=round(top * BLOCK / h, 4),
            w=round(min((right + 1) * BLOCK, w) / w - left * BLOCK / w, 4),
            h=round(min((bottom + 1) * BLOCK, h) / h - top * BLOCK / h, 4),
        )
        for _, top, left, bottom, right in groups[:MAX_AREAS]
    ]


def _summary(result: CompareResult) -> tuple[str, str]:
    if result.identical_files:
        return "identical", "The two files are byte for byte the same."
    if result.phash_distance is None:
        return "unknown", "One of the pictures could not be read, so only the files were compared."
    d = result.phash_distance
    if d <= SAME_PICTURE:
        relation = "same"
        text = f"The same picture in two different files (fingerprints {d} of 64 bits apart)"
    elif d <= PROBABLY_SAME:
        relation = "similar"
        text = f"Probably the same picture, edited or saved differently ({d} of 64 bits apart)"
    elif result.matching_share is not None and result.matching_share >= 1 - MOSTLY_UNCHANGED:
        relation = "similar"
        text = (f"The same picture with parts changed: {result.matching_share:.0%} of the pixels match, although "
                f"the fingerprints are {d} of 64 bits apart")
    else:
        relation = "different"
        text = (f"Different pictures ({d} of 64 bits apart), or one was cropped, turned or mirrored, which changes "
                "the fingerprint")
    if result.changed_share is not None and relation != "different":
        if result.areas:
            n = len(result.areas)
            text += f"; {n} area{'s' if n != 1 else ''} changed, about {result.changed_share:.1%} of the picture."
        else:
            text += "; no area changed beyond saving noise."
    elif not result.same_shape and result.phash_distance is not None and relation != "different":
        text += "; their shapes differ (cropped or stretched), so they were not compared pixel by pixel."
    else:
        text += "."
    return relation, text


def compare_images(
    first: bytes, second: bytes, first_sha256: str, second_sha256: str,
    first_format: str | None = None, second_format: str | None = None,
) -> CompareResult:
    """Compare two (already validated) image files."""
    a, b = _open(first), _open(second)
    result = CompareResult(
        identical_files=first_sha256 == second_sha256,
        first=_facts(first, a, len(first), first_sha256, first_format),
        second=_facts(second, b, len(second), second_sha256, second_format),
        first_hashes=perceptual_hashes(first),
        second_hashes=perceptual_hashes(second),
    )
    if result.first_hashes and result.second_hashes:
        result.phash_distance = distance(result.first_hashes.phash, result.second_hashes.phash)
        result.dhash_distance = distance(result.first_hashes.dhash, result.second_hashes.dhash)
        result.ahash_distance = distance(result.first_hashes.ahash, result.second_hashes.ahash)

    if a is not None and b is not None:
        # At most WORK_SIDE, and no bigger than the smaller picture: a copy
        # made smaller lost fine detail, so the bigger one is compared at the
        # same size and loses it too.
        smaller_side = min(max(a.width, a.height), max(b.width, b.height) * max(a.width, a.height) / max(b.width, b.height))
        scale = min(1.0, WORK_SIDE / max(a.width, a.height), smaller_side / max(a.width, a.height))
        size = (max(1, round(a.width * scale)), max(1, round(a.height * scale)))
        result.work_width, result.work_height = size
        a_small = a.resize(size, Image.Resampling.LANCZOS)
        b_small = b.resize(size, Image.Resampling.LANCZOS)
        result.second_image = _data_url(b_small, "JPEG")
        result.same_shape = abs(a.width / a.height - b.width / b.height) <= ASPECT_TOLERANCE * (a.width / a.height)

        if result.same_shape:
            diff = np.abs(_smooth(a_small) - _smooth(b_small)).max(axis=2)
            # Saved again much harder? Then everything differs a little: the
            # bar rises with this pair's typical difference.
            changed = diff > min(NOISE_MAX, max(NOISE, NOISE_MEDIANS * float(np.median(diff))))
            result.matching_share = round(float((diff <= NOISE).mean()), 4)
            result.changed_share = round(float(changed.mean()), 4)
            result.areas = _areas(changed)

            # Faded grey copy of the first picture, changes in saffron (#ff9f1c),
            # stronger where the difference is bigger.
            grey = np.asarray(a_small.convert("L"), dtype=np.float32)[..., None] * 0.35 + 150
            strength = np.clip((diff - NOISE) / 64.0, 0, 1)[..., None] * changed[..., None]
            saffron = np.array([255, 159, 28], dtype=np.float32)
            picture = grey * (1 - strength) + saffron * strength
            result.difference_image = _data_url(Image.fromarray(picture.astype(np.uint8), "RGB"), "PNG")

    if result.areas and max(result.work_width, result.work_height) < SMALL_SIDE:
        result.note = (f"Compared at only {result.work_width} x {result.work_height} pixels (the smaller picture's "
                       "size). At this size, saving noise can look like a change: check the areas with your own eyes.")
    result.relation, result.summary = _summary(result)
    return result
