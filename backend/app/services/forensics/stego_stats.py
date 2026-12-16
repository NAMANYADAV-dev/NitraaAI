"""
stego_stats.py  -  steganography engine 2 of 6 (Statistical): more tests on
the lowest pixel bits, added to the chi-square and RS tests in stego.py.

WHAT IT ADDS:
    1. SPA, Sample Pairs Analysis (Dumitrescu, Wu & Wang, 2003). Looks at
       pairs of side-by-side pixels and counts how often they differ only
       in the lowest bit, are equal, or step up or down. Writing message
       bits changes those counts in a known way, so solving one small
       quadratic equation gives the share of pixels that carry hidden bits.
    2. A MIXED ESTIMATE (as StegExpose does): the average of the RS and SPA
       estimates. Two different tests that agree are more believable than
       either alone. Shown as a number; it gives no finding of its own.
    3. A ±1 TEST ("LSB matching", Ker's calibrated HCF-COM). Smarter tools
       change a value by +1 or -1 instead of replacing its last bit; the
       chi-square, RS and SPA tests cannot see that. It smooths the colour
       histogram a little. The test compares the histogram's "sharpness"
       (the centre of mass of its Fourier transform) with that of a copy
       shrunk to half size, which has no hidden data: a ratio well below
       the clean range means the histogram was smoothed.

MEASURED (40 clean pictures: 20 Windows wallpapers, full size and shrunk to
a third, the same kind of set stego.py's thresholds came from):
    SPA, clean          0.000 - 0.052
    SPA, data in 10 %   0.089 - 0.143       25 %  0.243 - 0.353
             50 %       0.484 - 0.575      100 %  0.943 - 1.000
    ±1 ratio, clean     0.82 - 1.10
    ±1 ratio, data ±1 in 25 % / 50 % / 100 %:  0.78-1.06 / 0.74-1.03 / 0.63-0.85
    On that set SPA looked very good. A wider check then showed its limits
    (all three colours of the wallpapers, plus 120 made-up pictures, some
    with heavy noise and clipped black / white spots, as night photos
    have):
                              false alarms   finds data in 10 % / 25 % / 50 %
        RS >= 0.22 (stego.py)     23 %             27 % / 99 % / 100 %
        SPA >= 0.15               26 %             49 % / 100 % / 100 %
        both >= 0.15              23 %             39 % / 99 % / 100 %
    Almost all false alarms were the noisy, clipped pictures; a wallpaper
    reached SPA 0.22 (RS 0.10). So SPA is no safer than RS, and scoring it
    would only add false alarms. The ±1 test does NOT separate either: it only reaches below the clean range with heavy ±1 hiding, and
    clean made-up pictures with even sensor-like noise gave 0.64-0.77
    (noise smooths the histogram exactly as ±1 hiding does; phone photos
    are noisy too). So the ±1 ratio is SHOWN, NEVER SCORED, until it is
    checked on the labelled image set (PLAN.md, score engine step 5).
    Wallpapers are not phone photos: SPA's thresholds get checked there
    again too.

SHOWN, NOT SCORED (decision 2026-12-16):
    Every finding of this engine is INFO: SPA, the mixed estimate, whether
    SPA agrees with RS, and the ±1 ratio are shown as a second opinion and
    never change the score. They get thresholds (and a score) once they
    are measured on the labelled set of REAL photos (PLAN.md, score engine
    step 5). The same check is due for stego.py's RS rule, which gave the
    same false alarms on the noisy, clipped made-up pictures.

WHEN IT DOES NOT RUN:
    Exactly when stego.py does not run its tests (JPEG, palette, tiny or
    non-lossless images): it reads stego.py's result to decide, and uses
    the same rows (big images are sampled every n-th row).
"""

import io

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.stego import StegoResult

TOOL = "stego-statistical"

SPA_AGREES_FROM = 0.15    # "SPA sees hidden bits" in the agreement text (not a score)
MATCHING_CLEAN_FROM = 0.82  # ±1 test: lowest clean wallpaper (shown only, never scored)
MATCHING_MIN_VALUES = 64  # fewer different values: the histogram test means nothing



class ChannelStats(BaseModel):
    """The added tests for one colour channel."""

    channel: str                     # "red", "green", "blue" or "grey"
    spa_estimate: float = 0.0        # SPA: share of pixels with hidden bits (0-1)
    rs_estimate: float = 0.0         # copied from stego.py, for the mix
    mixed_estimate: float = 0.0      # average of RS and SPA
    matching_ratio: float | None = None  # ±1 test; None = not measurable (too few values)


class StegoStatsResult(BaseModel):
    """What the Statistical engine found."""

    applicable: bool = False
    channels: list[ChannelStats] = Field(default_factory=list)
    # Over the channels: highest estimates, lowest ±1 ratio.
    spa_estimate: float = 0.0
    mixed_estimate: float = 0.0
    matching_ratio: float | None = None
    findings: list[Finding] = Field(default_factory=list)


# ------------------------------------------------------------------- tests --
def spa_estimate(channel: np.ndarray) -> float:
    """Sample Pairs Analysis over side-by-side pixels: hidden share 0-1."""
    u = channel[:, :-1].astype(np.int32).ravel()
    v = channel[:, 1:].astype(np.int32).ravel()
    pairs = u.size
    if pairs == 0:
        return 0.0
    v_even = (v & 1) == 0
    x = np.count_nonzero((v_even & (u < v)) | (~v_even & (u > v)))
    y = np.count_nonzero((v_even & (u > v)) | (~v_even & (u < v)))
    z = np.count_nonzero(u == v)
    w = np.count_nonzero(((u >> 1) == (v >> 1)) & (u != v))   # differ only in the lowest bit

    # (w + z)/2 * p^2 + (2x - pairs) * p + (y - x) = 0; the smaller root is p.
    a = 0.5 * (w + z)
    b = 2.0 * x - pairs
    c = float(y - x)
    if a == 0:
        return 0.0
    root = max(b * b - 4 * a * c, 0.0) ** 0.5   # a tiny negative is a double root
    p = min((-b + root) / (2 * a), (-b - root) / (2 * a))
    return float(min(max(p, 0.0), 1.0))


def _hcf_com(channel: np.ndarray) -> float:
    """Centre of mass of the histogram's Fourier transform (first half)."""
    histogram = np.bincount(channel.ravel(), minlength=256).astype(np.float64)
    magnitude = np.abs(np.fft.fft(histogram))[1:129]
    total = magnitude.sum()
    return float((np.arange(1, 129) * magnitude).sum() / total) if total else 0.0


def matching_ratio(channel: np.ndarray) -> float | None:
    """±1 test: COM of the picture / COM of a half-size copy (None = not measurable)."""
    if np.unique(channel).size < MATCHING_MIN_VALUES:
        return None
    h, w = channel.shape[0] // 2 * 2, channel.shape[1] // 2 * 2
    if h < 2 or w < 2:
        return None
    c = channel[:h, :w].astype(np.int32)
    half = ((c[0::2, 0::2] + c[1::2, 0::2] + c[0::2, 1::2] + c[1::2, 1::2]) // 4).astype(np.uint8)
    reference = _hcf_com(half)
    return round(_hcf_com(channel) / reference, 4) if reference else None


# -------------------------------------------------------------------- main --
def analyze_stego_stats(data: bytes, stego: StegoResult) -> StegoStatsResult:
    """SPA, the mixed estimate and the ±1 test, where stego.py ran its tests."""
    result = StegoStatsResult()
    if not stego.applicable or not stego.channels:
        return result   # stego.py already says why
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            if stego.channels[0].channel == "grey":
                pixels = np.asarray(img.convert("L"), dtype=np.uint8)[..., None]
            else:
                pixels = np.asarray(img.convert("RGB"), dtype=np.uint8)
    except Exception:
        return result

    result.applicable = True
    sample = pixels[:: max(1, stego.sampled_rows_every)]
    for i, measured in enumerate(stego.channels):
        channel = sample[..., i]
        spa = round(spa_estimate(channel), 4)
        result.channels.append(ChannelStats(
            channel=measured.channel,
            spa_estimate=spa,
            rs_estimate=measured.rs_estimate,
            mixed_estimate=round((spa + measured.rs_estimate) / 2, 4),
            matching_ratio=matching_ratio(channel),
        ))
    result.spa_estimate = max(c.spa_estimate for c in result.channels)
    result.mixed_estimate = max(c.mixed_estimate for c in result.channels)
    ratios = [c.matching_ratio for c in result.channels if c.matching_ratio is not None]
    result.matching_ratio = min(ratios) if ratios else None

    result.findings = [_finding(result, stego)]
    return result


def _finding(result: StegoStatsResult, stego: StegoResult) -> Finding:
    """One INFO finding: the added numbers, as a second opinion (never scored)."""
    spa, mixed, ratio = result.spa_estimate, result.mixed_estimate, result.matching_ratio
    spa_pct, mixed_pct, rs_pct = round(spa * 100), round(mixed * 100), round(stego.rs_estimate * 100)
    stego_flagged = any(f.severity != Severity.INFO for f in stego.findings)
    spa_sees = spa >= SPA_AGREES_FROM
    if spa_sees and stego_flagged:
        opinion = "agrees with the RS and chi-square tests: it also sees changed lowest bits"
    elif not spa_sees and not stego_flagged:
        opinion = "agrees with the RS and chi-square tests: it sees nothing unusual either"
    elif spa_sees:
        opinion = "sees more changed lowest bits than the RS and chi-square tests do"
    else:
        opinion = "does not see the changed lowest bits the RS or chi-square test reported"
    return Finding(
        tool=TOOL, severity=Severity.INFO,
        title=f"Sample pairs: about {spa_pct} % of the lowest bits changed",
        detail=(f"Sample Pairs Analysis {opinion} (SPA {spa_pct} %, RS {rs_pct} %, mixed {mixed_pct} %). "
                "These numbers are a second opinion and do not change the score yet: heavy noise and clipped "
                "black or white areas can raise them in clean photos too."
                + (f" The ±1 test ratio is {ratio:.2f} (lower = smoother histogram, as ±1 hiding leaves; noisy "
                   "photos give low values too)." if ratio is not None else "")),
        evidence={"spa_estimate": spa, "mixed_estimate": mixed, "rs_estimate": stego.rs_estimate,
                  "matching_ratio": ratio},
    )
