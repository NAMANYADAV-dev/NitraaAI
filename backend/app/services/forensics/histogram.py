"""
histogram.py  -  Phase 3 tool: histogram check (signs of brightness,
contrast or levels editing).

WHAT IT DOES:
    `analyze_histogram(data)` returns a HistogramResult with:
        - the four histograms (red, green, blue, brightness), 256 counts
          each, for the chart on the website
        - how "combed" each colour's histogram is, and which brightness
          values are the gaps and spikes (to highlight on the chart)
        - how much of the photo is pure black or pure white (clipped)
        - Findings

WHAT A HISTOGRAM IS:
    For every brightness value 0-255, how many pixels have it. A photo
    straight from a camera has a SMOOTH histogram: the camera applies its
    brightness curve while the picture still has more than 256 levels
    (10-14 bits), and only then rounds to 8 bits.

THE EVIDENCE - THE "COMB":
    Stretching contrast or levels on an 8-bit picture AFTERWARDS spreads
    256 values over a wider range: some values can no longer occur, so the
    histogram gets regularly spaced GAPS (like the teeth of a comb).
    Squeezing (e.g. gamma, lowering contrast) does the opposite: several
    old values land on one new value, giving regularly spaced SPIKES.
    JPEG saving blurs the teeth a little, but they stay visible as dips.

    So for every value, its count is compared with the average of its two
    direct neighbours. A count under half of that is a gap, over 1.6x
    that a spike - and only when the difference is far bigger than the
    chance variation of that many pixels. The share of gaps + spikes is the "comb share".

    This shows the picture was adjusted after it was taken. That is
    editing, but very common and usually innocent (a brightness fix), so
    it is only a LOW finding: worth knowing, never a verdict by itself.

    Clipping (many pixels at pure black or white) is only noted (INFO):
    blown-out skies and deep shadows are normal in real photos.

WHEN IT CANNOT TELL:
    - JPEG HIDES THE COMB. Tests showed that saving as JPEG (even at
      quality 95) wipes it out completely: JPEG stores brightness and
      colour mixed (YCbCr) and rounds each pixel by a few levels, which
      fills the gaps. So the comb can only be seen in lossless files (PNG,
      TIFF, BMP, lossless WebP). For a JPEG with no comb, the tool says
      "cannot tell", never "smooth". The chart and clipping still work.
    - Drawings, screenshots and logos have few colours and a spiky
      histogram by nature: skipped with an honest note.
    - Small or very flat pictures have too few pixels per value.
    - A photo shrunk AFTER the edit loses the comb (shrinking averages
      pixels, which fills the gaps). A plain brightness shift (+20 to
      every pixel) moves the histogram without combing it.

SPEED:
    Never shrinks the photo (that would hide the comb). Photos above 8
    megapixels are read at every 2nd (or 3rd ...) pixel instead, which
    keeps the exact values.
"""

import io

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "histogram"

MAX_PIXELS = 8_000_000      # above this, read every n-th pixel (no averaging)
GAP_RATIO = 0.5             # count under half its two neighbours' average: a gap
SPIKE_RATIO = 1.6           # count over 1.6x that average: a spike
NOISE_LIMIT = 5.0           # ... and different by more than 5x the chance variation
MIN_PER_VALUE = 40          # values with fewer pixels around them are not judged
MIN_JUDGED = 48             # need at least this many judged values per colour
COMB_SHARE = 0.05           # this share of gaps + spikes in a colour: combed
CLIP_SHARE = 0.05           # 5 % of pixels at pure black or white: worth a note
FEW_COLOURS = 64            # fewer occupied brightness values: a drawing, not a photo
TOP_HEAVY = 0.5             # the 10 most common values hold half the pixels: a drawing
CHANNELS = ("red", "green", "blue")


class ChannelComb(BaseModel):
    """How combed one colour's histogram is."""

    channel: str
    judged_values: int        # brightness values with enough pixels to judge
    gaps: list[int]           # values far below their neighbours
    spikes: list[int]         # values far above their neighbours
    comb_share: float         # (gaps + spikes) / judged_values


class HistogramResult(BaseModel):
    """What the histogram check found."""

    applicable: bool = False
    pixels_read: int = 0
    sampled: bool = False                 # big photo: every n-th pixel was read
    # 256 counts each, for the chart.
    red: list[int] = Field(default_factory=list)
    green: list[int] = Field(default_factory=list)
    blue: list[int] = Field(default_factory=list)
    luminance: list[int] = Field(default_factory=list)
    photo_like: bool | None = None        # False = drawing / screenshot: comb not judged
    channels: list[ChannelComb] = Field(default_factory=list)
    combed: bool = False
    # False for JPEGs: their saving hides the comb (see "WHEN IT CANNOT TELL").
    comb_visible: bool | None = None
    shadows_clipped: float | None = None  # share of pixels with brightness 0-1
    highlights_clipped: float | None = None  # share with brightness 254-255
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _comb(channel: str, hist: np.ndarray, total: int) -> ChannelComb:
    """Gaps and spikes of one histogram (the 0 and 255 ends are left out:
    clipping piles pixels there for other reasons)."""
    counts = hist.astype(np.float64)
    # Each value against the average of its TWO direct neighbours. The side
    # of a natural peak changes smoothly, so it matches that average; a
    # comb tooth does not.
    around = np.zeros(256)
    around[1:255] = (counts[:-2] + counts[2:]) / 2
    judged = np.zeros(256, dtype=bool)
    judged[1:255] = around[1:255] >= max(MIN_PER_VALUE, total * 2e-5)
    # Pixel counts vary by chance by about sqrt(count). A tooth must differ
    # by much more than that, not only by a big percentage.
    significant = np.abs(counts - around) > NOISE_LIMIT * np.sqrt(np.maximum(around, 1))
    gaps = judged & significant & (counts < GAP_RATIO * around)
    spikes = judged & significant & (counts > SPIKE_RATIO * around)
    n = int(judged.sum())
    return ChannelComb(
        channel=channel,
        judged_values=n,
        gaps=np.nonzero(gaps)[0].tolist(),
        spikes=np.nonzero(spikes)[0].tolist(),
        comb_share=round(float((gaps.sum() + spikes.sum()) / n), 4) if n else 0.0,
    )


def _info(title: str, detail: str) -> Finding:
    return Finding(tool=TOOL, severity=Severity.INFO, title=title, detail=detail)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_histogram(data: bytes) -> HistogramResult:
    """Read the histograms and look for the comb of a brightness edit."""
    result = HistogramResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            is_jpeg = img.format == "JPEG"
            rgb = np.asarray(img.convert("RGB"))
    except Exception:
        return result

    h, w = rgb.shape[:2]
    if h * w < 64 * 64:
        return result
    step = int(np.ceil(np.sqrt(h * w / MAX_PIXELS)))
    if step > 1:
        rgb = rgb[::step, ::step]               # every n-th pixel: exact values, no averaging
        result.sampled = True
    pixels = rgb.reshape(-1, 3)
    total = len(pixels)
    result.applicable = True
    result.pixels_read = total

    hists = [np.bincount(pixels[:, c], minlength=256) for c in range(3)]
    # Brightness with the usual weights (ITU-R BT.601), rounded like Pillow's "L".
    luma = (pixels @ np.array([299, 587, 114]) + 500) // 1000
    luma_hist = np.bincount(luma, minlength=256)
    result.red, result.green, result.blue = (hh.tolist() for hh in hists)
    result.luminance = luma_hist.tolist()
    result.shadows_clipped = round(float(luma_hist[:2].sum() / total), 4)
    result.highlights_clipped = round(float(luma_hist[254:].sum() / total), 4)

    # ---- Photo or drawing? ----
    # The pure black / white ends are left out: a blown-out sky piles pixels
    # there in a real photo too (that is clipping, noted below).
    middle = luma_hist[2:254]
    occupied = int((middle > total * 1e-5).sum())
    top10 = float(np.sort(middle)[-10:].sum() / max(int(middle.sum()), 1))
    result.photo_like = occupied >= FEW_COLOURS and top10 < TOP_HEAVY
    if not result.photo_like:
        result.findings.append(_info(
            "Not a photo-like image",
            "This picture uses few distinct colours (a drawing, screenshot, logo or graphic). Its histogram is "
            "spiky by nature, so it says nothing about editing.",
        ))
        return result

    # ---- The comb ----
    result.channels = [_comb(name, hh, total) for name, hh in zip(CHANNELS, hists)]
    usable = [c for c in result.channels if c.judged_values >= MIN_JUDGED]
    combed = [c for c in usable if c.comb_share >= COMB_SHARE]
    result.combed = bool(combed)
    result.comb_visible = not is_jpeg

    if not usable:
        result.findings.append(_info(
            "Too few brightness values to judge",
            "The picture is small or very even, so there are too few pixels per brightness value to tell a "
            "smooth histogram from a combed one.",
        ))
    elif combed:
        worst = max(combed, key=lambda c: c.comb_share)
        kinds = []
        if worst.gaps:
            kinds.append(f"{len(worst.gaps)} gaps")
        if worst.spikes:
            kinds.append(f"{len(worst.spikes)} spikes")
        names = " and ".join(c.channel for c in combed) if len(combed) < 3 else "all three colours"
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Brightness or contrast was adjusted after the photo was taken",
            detail=(
                f"The histogram of {names} has a comb pattern ({' and '.join(kinds)} in {worst.channel}). A camera "
                "gives a smooth histogram; regularly spaced gaps or spikes appear when brightness, contrast, levels "
                "or curves are changed on the finished picture. This is editing, but usually an innocent fix, so "
                "it is only a hint on its own."
            ),
            evidence={
                "channels": [c.channel for c in combed],
                "comb_share": worst.comb_share,
                "gaps": len(worst.gaps),
                "spikes": len(worst.spikes),
            },
        ))
    elif is_jpeg:
        result.findings.append(_info(
            "JPEG saving hides this sign",
            "A brightness or contrast edit leaves a comb of gaps in the histogram, but saving as JPEG fills those "
            "gaps in again, so a JPEG cannot show whether it was adjusted. The charts still show the photo's real "
            "brightness spread.",
        ))
    else:
        result.findings.append(_info(
            "Histogram is smooth",
            "No comb of gaps or spikes: no sign that brightness or contrast was stretched after the photo was "
            "taken. A plain brightness shift, or an edit followed by resizing, leaves no comb.",
        ))

    # ---- Clipping (a note only) ----
    clipped = []
    if result.shadows_clipped >= CLIP_SHARE:
        clipped.append(f"{result.shadows_clipped:.0%} pure black")
    if result.highlights_clipped >= CLIP_SHARE:
        clipped.append(f"{result.highlights_clipped:.0%} pure white")
    if clipped:
        result.findings.append(_info(
            "Part of the photo is clipped",
            f"{' and '.join(clipped).capitalize()}: detail there is lost. Common with a bright sky or deep "
            "shadows, and also after strong contrast edits.",
        ))
    return result
