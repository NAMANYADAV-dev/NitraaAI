"""
perceptual_hash.py  -  "looks the same" fingerprints of the PICTURE.

WHAT IT DOES:
    `perceptual_hashes(data)` returns three 64-bit fingerprints, each as 16
    hex characters, computed from what the picture LOOKS like, not from its
    bytes:
        - pHash (perceptual): shrink to 32 x 32 grey, take the DCT (the same
          frequency maths JPEG uses), keep the 8 x 8 lowest frequencies, and
          write 1 where a value is above their median. The most robust.
        - dHash (difference): shrink to 9 x 8 grey, write 1 where a pixel is
          brighter than the one to its right. Follows the picture's shading.
        - aHash (average): shrink to 8 x 8 grey, write 1 where a pixel is
          brighter than the average. The simplest.
    The steps, bit order and hex form follow the popular `imagehash` Python
    library (same shrinking, unnormalised DCT, median). Checked on 8 Windows
    wallpapers: all 24 values identical to imagehash 4.x (one, a flat
    single-colour picture, only after the rounding fix in pHash below).

WHY IT MATTERS:
    SHA-256 changes completely when one byte changes, so a resized,
    re-saved or WhatsApp-forwarded copy has a totally different SHA-256.
    These fingerprints stay (almost) the same for such copies. The number of
    bits that differ (the "distance", 0-64) says how alike two pictures are.
    Measured on Windows wallpapers: re-saved at quality 40, shrunk to 400 px,
    brightened 15 % or saved as PNG = 0-2 bits; other photos = 24+ bits.
        0-5     the same picture (re-saved, resized, slightly recoloured)
        6-12    probably the same, edited a little
        13+     different pictures, OR the same one cropped: cutting off
                even 5 % of the edges moved pHash by 16 bits. Rotation and
                mirroring also change it completely.
    Used by #13 (compare two images).

    Pure NumPy and Pillow: the DCT is a small matrix product, no scipy.
"""

import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel

SAME_PICTURE = 5      # distance up to this: the same picture
PROBABLY_SAME = 12    # up to this: probably the same, edited a little

_N = 32
# DCT-II matrix, unnormalised like scipy.fftpack.dct (what imagehash uses):
# y[k] = 2 * sum_n x[n] * cos(pi * k * (2n + 1) / (2N)).
_DCT = 2 * np.cos(np.pi * np.arange(_N)[:, None] * (2 * np.arange(_N)[None, :] + 1) / (2 * _N))


class PerceptualHashes(BaseModel):
    """Three 'looks the same' fingerprints, 16 hex characters each."""

    phash: str
    dhash: str
    ahash: str


def _hex(bits: np.ndarray) -> str:
    """64 booleans (row by row) as 16 hex characters, first bit = highest."""
    return np.packbits(bits.astype(np.uint8).ravel()).tobytes().hex()


def _grey(picture: Image.Image, size: tuple[int, int]) -> np.ndarray:
    return np.asarray(picture.resize(size, Image.Resampling.LANCZOS), dtype=np.float64)


def perceptual_hashes(data: bytes) -> PerceptualHashes | None:
    """The three fingerprints, or None when the picture cannot be read."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            picture = ImageOps.exif_transpose(img).convert("L")   # upright, so a rotated copy still matches
    except Exception:
        return None

    pixels = _grey(picture, (_N, _N))
    low = (_DCT @ pixels @ _DCT.T)[:8, :8]
    # A flat picture has every frequency but the first at exactly 0; the
    # matrix maths leaves rounding crumbs (1e-13) whose random signs would
    # become random bits. Make them real zeros, as scipy's DCT gives.
    low[np.abs(low) < 1e-9 * max(1.0, float(np.abs(low).max()))] = 0.0
    phash = low > np.median(low)

    pixels = _grey(picture, (9, 8))
    dhash = pixels[:, 1:] > pixels[:, :-1]

    pixels = _grey(picture, (8, 8))
    ahash = pixels > pixels.mean()

    return PerceptualHashes(phash=_hex(phash), dhash=_hex(dhash), ahash=_hex(ahash))


def distance(a: str, b: str) -> int:
    """Bits that differ between two fingerprints (0 = identical, 64 = opposite)."""
    return (int(a, 16) ^ int(b, 16)).bit_count()


def likeness(dist: int) -> str:
    """Plain words for a pHash distance."""
    if dist <= SAME_PICTURE:
        return "the same picture"
    if dist <= PROBABLY_SAME:
        return "probably the same picture, edited a little"
    return "different pictures (or one was cropped, turned or mirrored)"
