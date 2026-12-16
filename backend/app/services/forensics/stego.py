"""
stego.py  -  Phase 4 tool: data hidden in the lowest bits of the pixels.

WHAT IT DOES:
    `analyze_stego(data)` returns a StegoResult with:
        - BIT PLANES: pictures of bit 0 (the lowest) and bit 1 of each
          colour, for the user to look at. In a normal photo the lowest bit
          is fine grain that still follows the picture a little (edges,
          sky, shadows); bit 1 shows the picture more clearly. Hidden data
          turns bit 0 into even, featureless noise, often only in one part
          (the start of the image, where simple tools write first).
        - CHI-SQUARE TEST (Westfeld & Pfitzmann, 1999): replacing the last
          bit with message bits makes each pair of values (2k, 2k+1) equally
          common. The test measures how equal the pairs are, over a growing
          part of the image from the top. Simple tools write from the first
          pixel on, so the test also estimates HOW MUCH was written.
        - RS ANALYSIS (Fridrich, Goljan & Du, 2001): flips the lowest bits
          of small groups of pixels in two ways and counts how many groups
          get rougher ("regular") or smoother ("singular"). Clean photos
          react the same to both kinds of flip; hidden bits make them react
          differently, and the size of the gap estimates the share of
          pixels that carry hidden data, even when the bits were scattered
          over the whole image at random.

WHEN IT CANNOT TELL:
    - JPEG: saving as JPEG throws the lowest bits away, so nothing hidden
      in them survives. JPEG hiding tools (JSteg, F5, OutGuess) write into
      the compressed numbers instead (stego_frequency.py tests those). For
      a JPEG the bit planes are still drawn, but no test is run.
    - Palette images (GIF, 8-bit PNG) store colour NUMBERS, not colours:
      lowest-bit tests on them mean nothing. Shown, not tested.
    - Small images (under MIN_PIXELS) give too few samples to measure.
    - Very little hidden data (a few per cent of the pixels) is too small
      to see: the estimate stays inside the noise of a clean photo.

SAFETY / SPEED:
    The pixels are never resized for the tests (resizing would mix the
    bits). Big images are SAMPLED by taking every n-th row, which keeps
    whole rows of real neighbours (RS needs them) and caps the work.
"""

import base64
import io
import math

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "stego"

LOSSLESS = {"PNG", "BMP", "TIFF", "WEBP", "PPM", "TGA"}
MAX_TEST_PIXELS = 4_000_000     # per channel, after row sampling
MIN_PIXELS = 10_000             # smaller images are not tested
PLANE_MAX_SIDE = 640            # bit-plane pictures sent to the browser

# Chi-square: the image is cut into slices (reading order), each tested on
# its own: up to CHI_STEPS slices of at least CHI_MIN_SLICE values. Smaller
# slices have so few values per level that chance looks like equal pairs.
CHI_STEPS = 100
CHI_MIN_SLICE = 20_000
CHI_MIN_EXPECTED = 5            # pairs seen fewer times than this are skipped
CHI_EMBEDDED_P = 0.95           # p above this = pairs equalised
CHI_ACROSS_RATIO = 2.0          # "across" pairs must be this much rougher (see _chi_window)
CHI_RANDOM_MIN = 0.2            # random bits leave pairs about 0.5 apart (per pair); far less = drawn

# RS: share of the pixels that carry hidden bits, estimated. Measured on
# 72 clean pictures (36 Windows wallpapers, full size and shrunk, as PNG):
# most 0-0.07, smooth computer-made backgrounds up to 0.17. Hidden data in
# 25 % of the values gave 0.17-0.30, in 50 % 0.34-0.54, in 100 % ~1.
RS_SUSPICIOUS = 0.22            # above every clean picture measured: possible
RS_STRONG = 0.40                # clearly embedded

# Chi-square: a part this big (from the top) with equalised pairs. No clean
# picture had any. Steps in a flat area (sky) can miss, so a part counts
# when CHI_STEADY of its steps are equalised.
CHI_STRONG_SHARE = 0.10
CHI_STEADY = 0.9


class ChannelStego(BaseModel):
    """The tests for one colour channel."""

    channel: str                     # "red", "green", "blue" or "grey"
    chi_p_full: float = 0.0          # chi-square p over the whole image (1 = pairs equal)
    chi_written_full: bool = False   # ... and the across pairs say it is not a smooth histogram
    chi_embedded_share: float = 0.0  # share from the top that looks written
    rs_estimate: float = 0.0         # RS: share of pixels with hidden bits (0-1)
    chi_curve: list[float] = Field(default_factory=list)  # p of each slice, top to bottom (for a chart)


class BitPlane(BaseModel):
    """One bit plane picture."""

    channel: str
    bit: int                         # 0 = lowest
    image: str                       # PNG data URL, black and white


class StegoResult(BaseModel):
    """What the steganography tool found."""

    applicable: bool = False         # were the tests run?
    reason: str = ""                 # why not, when they were not
    image_format: str = ""
    sampled_rows_every: int = 1      # 1 = every row was used
    channels: list[ChannelStego] = Field(default_factory=list)
    planes: list[BitPlane] = Field(default_factory=list)
    # Best estimates over the channels.
    rs_estimate: float = 0.0
    chi_embedded_share: float = 0.0
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Chi-square
# ---------------------------------------------------------------------------
def _pair_chi(first: np.ndarray, second: np.ndarray) -> tuple[float, int]:
    """Chi-square of the first bin of each pair against the pair's mean."""
    expected = (first + second) / 2
    keep = expected >= CHI_MIN_EXPECTED
    return float((((first[keep] - expected[keep]) ** 2) / expected[keep]).sum()), int(keep.sum())


def _chi_window(values: np.ndarray) -> tuple[float, bool]:
    """(p, written) for one part of the image.

    p: how equal the (2k, 2k+1) pairs are (near 1 = equalised).
    written: equalised AND the "across" pairs (2k+1, 2k+2) are clearly
    LESS equal. Hidden bits only even out pairs that share all bits but the
    last; a naturally smooth histogram evens out both kinds, and then the
    test cannot tell (RS still can). Measured: clean smooth histograms and
    hidden bits BOTH give about 0.5 per pair within; only the across pairs
    differ, and only when the histogram is bumpy (as in most real photos:
    JPEG decoding and edits leave bumps)."""
    hist = np.bincount(values, minlength=256).astype(np.float64)
    within, df_within = _pair_chi(hist[0::2], hist[1::2])
    across, df_across = _pair_chi(hist[1:-1:2], hist[2::2])
    if df_within < 2 or df_across < 1:
        return 0.0, False
    p = _chi2_survival(within, df_within - 1)
    rougher_across = across / df_across >= CHI_ACROSS_RATIO * max(within / df_within, 1e-9)
    # Random message bits leave each pair a little uneven (a coin-toss
    # spread, about 0.5 per pair). Pairs far MORE equal than that come from
    # a drawn pattern (a gradient, an enlarged picture), not hidden bits.
    random_like = within / df_within >= CHI_RANDOM_MIN
    return p, p >= CHI_EMBEDDED_P and rougher_across and random_like


def _chi2_survival(x: float, df: int) -> float:
    """P(chi-square with df degrees > x), by the Wilson-Hilferty formula
    (accurate to about 0.01 for df >= 3; no scipy needed)."""
    if x <= 0:
        return 1.0
    v = 2.0 / (9.0 * df)
    z = ((x / df) ** (1.0 / 3.0) - (1.0 - v)) / math.sqrt(v)
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _chi_test(channel: np.ndarray) -> tuple[list[float], list[bool], float, bool]:
    """Each slice of the pixels (reading order) on its own, and the whole
    image: (p per slice, written per slice, p whole, written whole)."""
    flat = channel.ravel()
    n = len(flat)
    steps = max(1, min(CHI_STEPS, n // CHI_MIN_SLICE))
    curve, written = [], []
    for step in range(steps):
        p, w = _chi_window(flat[n * step // steps : n * (step + 1) // steps])
        curve.append(round(p, 4))
        written.append(w)
    p_full, w_full = _chi_window(flat)
    return curve, written, round(p_full, 4), w_full


def _embedded_share(written: list[bool]) -> float:
    """How far from the top the slices are written (sequential writing):
    the longest start whose slices are at least CHI_STEADY written.
    A few misses are allowed: a flat area (sky) gives too few values."""
    best, hits = 0, 0
    for step, w in enumerate(written, start=1):
        hits += w
        if w and hits >= CHI_STEADY * step:
            best = step
    return round(best / max(1, len(written)), 2)


# ---------------------------------------------------------------------------
# RS analysis
# ---------------------------------------------------------------------------
def _flip(x: np.ndarray) -> np.ndarray:
    """F1: 0<->1, 2<->3, ... (flip the lowest bit)."""
    return x ^ 1


def _flip_shifted(x: np.ndarray) -> np.ndarray:
    """F-1: -1<->0, 1<->2, 3<->4 ... (the 'other' flip)."""
    return ((x + 1) ^ 1) - 1


MASK = np.array([0, 1, 1, 0], dtype=bool)


def _rs_counts(groups: np.ndarray) -> tuple[float, float, float, float]:
    """Shares of Regular and Singular groups under the mask M and -M."""
    def rough(g: np.ndarray) -> np.ndarray:
        return np.abs(np.diff(g, axis=1)).sum(axis=1)

    base = rough(groups)
    out = []
    for flip in (_flip, _flip_shifted):
        changed = groups.copy()
        changed[:, MASK] = flip(changed[:, MASK])
        after = rough(changed)
        out += [float((after > base).mean()), float((after < base).mean())]
    return out[0], out[1], out[2], out[3]       # R_M, S_M, R_-M, S_-M


def _rs_estimate(channel: np.ndarray) -> float:
    """Share of pixels carrying hidden bits (0 = clean, 1 = all)."""
    h, w = channel.shape
    w4 = w - w % 4
    if w4 < 4:
        return 0.0
    groups = channel[:, :w4].astype(np.int32).reshape(-1, 4)
    r_m, s_m, r_n, s_n = _rs_counts(groups)
    r_m1, s_m1, r_n1, s_n1 = _rs_counts(groups ^ 1)          # every lowest bit flipped
    d0, d1 = r_m - s_m, r_m1 - s_m1
    n0, n1 = r_n - s_n, r_n1 - s_n1
    a = 2 * (d1 + d0)
    b = n0 - n1 - d1 - 3 * d0
    c = d0 - n0
    if abs(a) < 1e-12:
        if abs(b) < 1e-12:
            return 0.0
        z = -c / b
    else:
        disc = b * b - 4 * a * c
        if disc < 0:
            disc = 0.0       # rounding when (almost) every bit was written: use the vertex
        roots = ((-b + math.sqrt(disc)) / (2 * a), (-b - math.sqrt(disc)) / (2 * a))
        z = min(roots, key=abs)
    if abs(z - 0.5) < 1e-12:
        return 1.0
    return float(min(1.0, max(0.0, z / (z - 0.5))))


# ---------------------------------------------------------------------------
# Bit-plane pictures
# ---------------------------------------------------------------------------
def _plane_image(channel: np.ndarray, bit: int) -> str:
    plane = ((channel >> bit) & 1).astype(np.uint8) * 255
    picture = Image.fromarray(plane, "L")
    if max(picture.size) > PLANE_MAX_SIDE:
        # NEAREST keeps real bits (no grey mixing), so noise stays noise.
        scale = PLANE_MAX_SIDE / max(picture.size)
        picture = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))),
                                 Image.Resampling.NEAREST)
    buffer = io.BytesIO()
    picture.convert("1").save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_stego(data: bytes) -> StegoResult:
    """Look for data hidden in the lowest bits of the pixels."""
    result = StegoResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format or ""
            mode = img.mode
            img = ImageOps.exif_transpose(img)
            if mode in ("L", "LA", "I;16", "I"):
                pixels = np.asarray(img.convert("L"), dtype=np.uint8)[..., None]
                names = ["grey"]
            else:
                pixels = np.asarray(img.convert("RGB"), dtype=np.uint8)
                names = ["red", "green", "blue"]
    except Exception:
        return result
    result.image_format = fmt
    h, w = pixels.shape[:2]

    # Bit planes for every image (a view; for JPEG too).
    result.planes = [
        BitPlane(channel=name, bit=bit, image=_plane_image(pixels[..., i], bit))
        for i, name in enumerate(names) for bit in (0, 1)
    ]

    # When the tests cannot mean anything, say why and stop.
    if fmt == "JPEG" or fmt == "MPO":
        result.reason = ("JPEG saving throws the lowest bits away, so nothing hidden in them survives. JPEG hiding "
                         "tools write into the compressed numbers instead: the Frequency engine tests those.")
    elif mode in ("P", "PA", "1", "I;16", "I"):
        result.reason = ("This image stores colour numbers from a palette (or not 8-bit values), so lowest-bit "
                         "tests on it mean nothing.")
    elif fmt not in LOSSLESS:
        result.reason = f"The tests only work on lossless files (PNG, BMP, TIFF, WebP); this is {fmt or 'unknown'}."
    elif h * w < MIN_PIXELS:
        result.reason = "The image is too small to measure."
    if result.reason:
        result.findings.append(Finding(
            tool=TOOL, severity=Severity.INFO,
            title="Hidden-bit tests do not apply to this file",
            detail=result.reason + " The bit-plane pictures are still shown in the Hidden bits tab.",
        ))
        return result

    result.applicable = True
    step = max(1, math.ceil(h * w / MAX_TEST_PIXELS))
    result.sampled_rows_every = step
    sample = pixels[::step]
    for i, name in enumerate(names):
        channel = sample[..., i]
        curve, written, p_full, written_full = _chi_test(channel)
        result.channels.append(ChannelStego(
            channel=name,
            chi_p_full=p_full,
            chi_written_full=written_full,
            chi_embedded_share=_embedded_share(written),
            rs_estimate=round(_rs_estimate(channel), 4),
            chi_curve=curve,
        ))
    result.rs_estimate = max(c.rs_estimate for c in result.channels)
    result.chi_embedded_share = max(c.chi_embedded_share for c in result.channels)
    # Every channel equalised over the WHOLE image: written everywhere,
    # even when its top part was too flat to show it step by step.
    if all(c.chi_written_full for c in result.channels):
        result.chi_embedded_share = 1.0

    # ---- Findings ----
    rs, chi = result.rs_estimate, result.chi_embedded_share
    rs_pct, chi_pct = round(rs * 100), round(chi * 100)
    if chi >= CHI_STRONG_SHARE or rs >= RS_STRONG:
        parts = []
        if chi >= CHI_STRONG_SHARE:
            parts.append(f"the top {chi_pct} % of the image has the even pairs of values that writing message "
                         "bits in order leaves (chi-square test)")
        if rs >= RS_STRONG:
            parts.append(f"about {rs_pct} % of the pixels seem to carry hidden bits (RS analysis)")
        result.findings.append(Finding(
            tool=TOOL, severity=Severity.HIGH,
            title="Data hidden in the lowest bits of the pixels",
            detail=(
                "The lowest bit of each colour behaves like a hidden message, not like a photo: "
                + "; and ".join(parts) + ". This is how steganography tools hide text or files in a picture "
                "without any visible change. The bit planes in the Hidden bits tab show where."
            ),
            evidence={"rs_estimate": rs, "chi_embedded_share": chi},
        ))
    elif rs >= RS_SUSPICIOUS:
        result.findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title="The lowest bits may hold hidden data",
            detail=(
                f"RS analysis estimates that about {rs_pct} % of the pixels carry changed lowest bits, more than a "
                "clean photo shows. It can be a small hidden message, or heavy noise or editing that disturbed the "
                "lowest bits. Compare the bit planes in the Hidden bits tab."
            ),
            evidence={"rs_estimate": rs, "chi_embedded_share": chi},
        ))
    else:
        result.findings.append(Finding(
            tool=TOOL, severity=Severity.INFO,
            title="No data found in the lowest bits",
            detail=(
                f"Both tests look like a clean picture (RS estimate {rs_pct} %). A very small message, or one "
                "hidden with a smarter method, can still go unseen."
            ),
        ))
    return result
