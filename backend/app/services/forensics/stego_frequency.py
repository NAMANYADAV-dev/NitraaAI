"""
stego_frequency.py  -  steganography engine 4 of 6 (Frequency): data hidden
in a JPEG's compressed numbers (DCT coefficients).

WHY JPEG NEEDS ITS OWN ENGINE:
    Saving as JPEG throws the lowest pixel bits away, so stego.py and the
    Pixel engine cannot work on it. JPEG hiding tools write into the
    numbers the JPEG actually stores instead: each 8x8 block of brightness
    becomes 64 "DCT coefficients", divided by a quantization table and
    rounded. JSteg replaces the lowest bit of those numbers; F5 lowers some
    of them by one.

HOW WE GET THE NUMBERS (no new library):
    Decode the brightness (Y), take the 8x8 DCT of every block (plain
    NumPy), divide by the file's own luminance table and round. That gives
    the stored numbers back almost exactly: on real wallpapers the leftover
    after rounding was 0.02 on average (0.11 for colour files). When it is
    above MAX_RESIDUAL (a quality-100 file, an odd decoder) the numbers are
    not trusted and nothing is tested.

WHAT IT TESTS:
    1. JSteg CHI-SQUARE (Westfeld & Pfitzmann on coefficients). Replacing
       the lowest bit makes each pair of values (2i, 2i+1) equally common;
       natural JPEG numbers fall off steeply, so the pairs are far apart.
       JSteg writes from the first block on, so the test runs on growing
       parts from the start (5 %, 10 % ... 100 %) and reports the largest
       part whose pairs are equalised (p > 0.95). 0 and 1 are left out, as
       JSteg skips them.
    2. F5 CALIBRATION (Fridrich, Goljan & Hogea 2002): compare how many
       numbers are 0, 1 and 2 in the file with a copy cropped by 4 pixels,
       which has fresh, untouched block borders. SHOWN ONLY (see below).

MEASURED (wallpaper JPEGs: 40 grey copies at quality 75 and 90, plus the 20
colour originals; hidden data made with the same quantization tables):
    chi-square, clean files                 nothing found in 60 of 60
    JSteg in 5 / 10 / 25 / 50 % of the numbers -> found in 10 / 28 / 60 / 82 %
    F5 estimate, clean                      -0.10 ... 0.80
    F5 estimate, F5 in 10 / 50 / 100 %      0.03-0.58 / 0.23-0.73 / 0.48-0.89
    So the chi-square never raised a false alarm, and when it fires it is
    right; it misses small messages. The F5 estimate overlaps clean files
    completely, so it is shown and NEVER scored, until it is measured on the
    labelled set of real photos (PLAN.md, score engine step 5).
    Not covered: OutGuess and other tools that repair the histogram.

SEVERITY:
    an equalised part of 10 % or more      HIGH   (as stego.py's chi-square)
    5 %                                    MEDIUM
    otherwise                              INFO   (with the F5 estimate)

LIMITS / SPEED:
    Only JPEG. Big images: the top rows up to MAX_PIXELS are used (JSteg
    starts at the top, so that is where it shows).
"""

import io
import math

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "stego-frequency"

MAX_PIXELS = 4_000_000      # top rows used at most
MAX_RESIDUAL = 0.2          # mean distance to whole numbers above this: numbers not trusted
STEPS = 20                  # growing parts: 5 %, 10 % ... 100 %
MIN_PART = 2000             # coefficients needed before a part is tested
MIN_PAIR = 10               # a pair seen fewer times is left out
EQUALISED_P = 0.95
STRONG_SHARE = 0.10         # HIGH from this share (as stego.py's CHI_STRONG_SHARE)
SOME_SHARE = 0.05           # MEDIUM
CALIBRATION_CROP = 4        # pixels cropped for the F5 calibration copy
F5_MODES = ((0, 1), (1, 0), (1, 1))

# The 8x8 DCT as a matrix: block -> C @ block @ C.T
_k = np.arange(8)
DCT = np.sqrt(2 / 8) * np.cos(np.pi * (2 * _k[None, :] + 1) * _k[:, None] / 16)
DCT[0] /= np.sqrt(2)


class StegoFrequencyResult(BaseModel):
    """What the Frequency engine found in a JPEG's numbers."""

    applicable: bool = False
    reason: str | None = None
    blocks_tested: int = 0
    residual: float | None = None          # mean distance to whole numbers (recovery quality)
    jsteg_share: float = 0.0               # largest part from the start with equalised pairs (0-1)
    jsteg_curve: list[float] = Field(default_factory=list)   # p of each growing part (for a chart)
    f5_estimate: float | None = None       # shown only, never scored
    findings: list[Finding] = Field(default_factory=list)


# ------------------------------------------------------------ the numbers --
def dct_blocks(y: np.ndarray) -> np.ndarray:
    """(n_blocks, 8, 8) DCT of an image whose sides are multiples of 8."""
    h, w = y.shape
    blocks = (y - 128.0).reshape(h // 8, 8, w // 8, 8).swapaxes(1, 2).reshape(-1, 8, 8)
    return DCT @ blocks @ DCT.T


def _luma(data: bytes) -> tuple[np.ndarray, np.ndarray] | None:
    """(brightness, luminance table 8x8) of a JPEG, or None."""
    with Image.open(io.BytesIO(data)) as img:
        if img.format not in ("JPEG", "MPO") or not getattr(img, "quantization", None):
            return None
        table = np.array(img.quantization[0], dtype=np.float64).reshape(8, 8)
        if img.mode == "L":
            y = np.asarray(img, dtype=np.float64)
        else:
            img.draft("YCbCr", img.size)     # decode straight to YCbCr: no colour round trip
            y = np.asarray(img.convert("YCbCr"), dtype=np.float64)[..., 0]
    rows = min(y.shape[0], max(8, MAX_PIXELS // max(y.shape[1], 1))) // 8 * 8
    return y[:rows, : y.shape[1] // 8 * 8], table


# ------------------------------------------------------------------ tests --
def _chi_p(values: np.ndarray) -> float | None:
    """Chi-square p that pairs (2i, 2i+1) are equally common (1 = equalised)."""
    found, counts = np.unique(values, return_counts=True)
    seen = dict(zip(found.tolist(), counts.tolist()))
    chi, pairs = 0.0, 0
    for even in range(int(found.min()) // 2 * 2, int(found.max()) + 1, 2):
        a, b = seen.get(even, 0), seen.get(even + 1, 0)
        if a + b < MIN_PAIR:
            continue
        expected = (a + b) / 2
        chi += (a - expected) ** 2 / expected
        pairs += 1
    if pairs < 2:
        return None
    df = pairs - 1
    # Survival function of chi-square(df) by the Wilson-Hilferty approximation.
    z = ((chi / df) ** (1 / 3) - (1 - 2 / (9 * df))) / math.sqrt(2 / (9 * df))
    return 0.5 * math.erfc(z / math.sqrt(2))


def jsteg_test(coefficients: np.ndarray) -> tuple[float, list[float]]:
    """(largest equalised share from the start, p of each growing part)."""
    ac = coefficients.reshape(-1, 64)[:, 1:].ravel()
    ac = ac[(ac != 0) & (ac != 1)]
    share, curve = 0.0, []
    for step in range(1, STEPS + 1):
        part = ac[: int(len(ac) * step / STEPS)]
        p = _chi_p(part) if len(part) >= MIN_PART else None
        curve.append(round(p, 4) if p is not None else 0.0)
        if p is not None and p > EQUALISED_P:
            share = step / STEPS
    return share, curve


def f5_estimate(y: np.ndarray, table: np.ndarray) -> float | None:
    """Fridrich's calibration: share of changed numbers estimated from the
    0 / 1 / 2 counts of low frequencies, against a copy cropped by 4 pixels."""
    crop = y[CALIBRATION_CROP:, CALIBRATION_CROP:]
    crop = crop[: crop.shape[0] // 8 * 8, : crop.shape[1] // 8 * 8]
    if crop.size == 0:
        return None
    stored = np.abs(np.round(dct_blocks(y) / table)).astype(np.int64)
    fresh = np.abs(np.round(dct_blocks(crop) / table)).astype(np.int64)
    betas = []
    for i, j in F5_MODES:
        h, r = stored[:, i, j], fresh[:, i, j]
        h0, h1 = np.sum(h == 0), np.sum(h == 1)
        r0, r1, r2 = np.sum(r == 0), np.sum(r == 1), np.sum(r == 2)
        denominator = r1 ** 2 + (r2 - r1) ** 2
        if denominator:
            betas.append((r1 * (h0 - r0) + (h1 - r1) * (r2 - r1)) / denominator)
    return round(float(np.mean(betas)), 4) if betas else None


# ------------------------------------------------------------------- main --
def analyze_stego_frequency(data: bytes) -> StegoFrequencyResult:
    """JSteg chi-square and the F5 estimate on a JPEG's luminance numbers."""
    result = StegoFrequencyResult()
    try:
        loaded = _luma(data)
    except Exception:
        return result
    if loaded is None:
        return result                       # not a JPEG: nothing to say
    y, table = loaded
    if y.shape[0] < 64 or y.shape[1] < 64:
        result.reason = "The image is too small to measure."
        return result

    raw = dct_blocks(y) / table
    coefficients = np.round(raw).astype(np.int64)
    result.residual = round(float(np.abs(raw - coefficients).mean()), 4)
    if result.residual > MAX_RESIDUAL:
        result.reason = ("The JPEG's numbers could not be read back exactly (very high quality or an unusual "
                         "encoder), so testing them would mean nothing.")
        return result

    result.applicable = True
    result.blocks_tested = int(coefficients.shape[0])
    result.jsteg_share, result.jsteg_curve = jsteg_test(coefficients)
    result.f5_estimate = f5_estimate(y, table)
    result.findings = [_finding(result)]
    return result


def _finding(result: StegoFrequencyResult) -> Finding:
    share = result.jsteg_share
    pct = round(share * 100)
    f5 = (f" The F5 estimate is {result.f5_estimate:.2f}; it is shown only, because clean photos give values from "
          "about -0.1 to 0.8 too." if result.f5_estimate is not None else "")
    evidence = {"jsteg_share": share, "f5_estimate": result.f5_estimate, "blocks_tested": result.blocks_tested}
    if share >= STRONG_SHARE:
        return Finding(
            tool=TOOL, severity=Severity.HIGH,
            title="Data hidden in the JPEG's compressed numbers",
            detail=(f"In the first {pct} % of the JPEG's stored numbers, each pair of values (2 and 3, 4 and 5 ...) is "
                    "equally common. Real JPEG numbers fall off steeply, so the pairs are far apart; writing message "
                    "bits into their lowest bit, as JSteg does from the first block on, evens them out. No clean "
                    "JPEG we measured showed this." + f5),
            evidence=evidence,
        )
    if share >= SOME_SHARE:
        return Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title="The JPEG's compressed numbers may hold hidden data",
            detail=(f"The first {pct} % of the JPEG's stored numbers has evened-out pairs of values, the trace JSteg "
                    "leaves. A short part like this can be a small hidden message." + f5),
            evidence=evidence,
        )
    return Finding(
        tool=TOOL, severity=Severity.INFO,
        title="No data found in the JPEG's compressed numbers",
        detail=("The chi-square test on the stored numbers looks like a normal JPEG. A small message, or a tool that "
                "repairs the statistics afterwards (OutGuess), can still go unseen." + f5),
        evidence=evidence,
    )
