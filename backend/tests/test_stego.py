"""
test_stego.py  -  data hidden in the lowest bits (services/forensics/stego.py).

WHAT IT CHECKS:
    1. A clean photo-like PNG gives INFO "No data found in the lowest bits".
    2. Hidden bits are found: written in order from the top (chi-square
       sees the written part) and scattered at random (RS estimates the
       share). 100 % gives HIGH with both tests agreeing.
    3. JPEG, palette and tiny images are not tested, and say why; the bit
       planes are still drawn.
    4. Grey images, the curve, the low-level helpers, and the score: a HIGH
       stego finding is "hiding data", so the verdict is malicious.
    Run with:   uv run pytest
"""

import io
from functools import lru_cache

import numpy as np
import pytest
from PIL import Image

from app.schemas.analysis import Verdict
from app.schemas.finding import Severity
from app.services.forensics import stego
from app.services.forensics.stego import analyze_stego
from app.services.scoring import score_findings

H, W = 480, 640


# ----------------------------------------------------------------- helpers --
@lru_cache
def photo() -> np.ndarray:
    """Photo-like picture: soft shapes at several sizes plus sensor grain."""
    rng = np.random.default_rng(3)
    out = np.zeros((H, W, 3))
    for step, amount in ((64, 50), (16, 25), (4, 10)):
        small = rng.normal(0, 1, (H // step + 2, W // step + 2, 3))
        small = Image.fromarray(((small + 4) * 30).clip(0, 255).astype(np.uint8))
        big = np.asarray(small.resize((W + 2 * step, H + 2 * step), Image.Resampling.BICUBIC), float)
        out += (big[:H, :W] / 30 - 4) * amount
    out += rng.normal(0, 2.5, out.shape)                     # sensor grain
    return (out + (120, 110, 95)).clip(0, 255).astype(np.uint8)


@lru_cache
def edited_photo() -> np.ndarray:
    """The photo after a contrast stretch, like most edited photos: some
    levels are skipped, so its histogram is bumpy. Only there can
    chi-square tell hidden bits from a naturally smooth histogram."""
    stretched = (photo().astype(float) - 60) * 1.6
    return stretched.clip(0, 255).round().astype(np.uint8)


def embed(pixels: np.ndarray, share: float, in_order: bool, seed: int = 0) -> np.ndarray:
    """Replace the lowest bit of `share` of the values with random message bits."""
    out = pixels.copy()
    flat = out.reshape(-1)
    n = int(len(flat) * share)
    rng = np.random.default_rng(seed)
    where = np.arange(n) if in_order else rng.choice(len(flat), n, replace=False)
    flat[where] = (flat[where] & 0xFE) | rng.integers(0, 2, n, dtype=np.uint8)
    return out


def save(pixels: np.ndarray, fmt: str = "PNG", **options) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, fmt, **options)
    return buffer.getvalue()


def severity(result) -> Severity:
    return result.findings[0].severity


# ------------------------------------------------------------ 1. clean --
def test_clean_photo_is_quiet():
    result = analyze_stego(save(photo()))
    assert result.applicable is True
    assert result.rs_estimate < stego.RS_SUSPICIOUS
    assert result.chi_embedded_share < stego.CHI_STRONG_SHARE
    assert [f.title for f in result.findings] == ["No data found in the lowest bits"]
    assert severity(result) == Severity.INFO


def test_smooth_gradient_is_quiet():
    ramp = np.tile(np.linspace(0, 255, W), (H, 1)).astype(np.uint8)
    result = analyze_stego(save(np.stack([ramp, ramp // 2, 255 - ramp], axis=2)))
    assert severity(result) == Severity.INFO


# ------------------------------------------------------- 2. hidden bits --
def test_everything_written_is_high():
    result = analyze_stego(save(embed(photo(), 1.0, in_order=True)))
    assert severity(result) == Severity.HIGH
    assert result.findings[0].title == "Data hidden in the lowest bits of the pixels"
    assert result.chi_embedded_share == 1.0
    assert result.rs_estimate > 0.8
    assert all(c.chi_p_full > 0.95 and c.chi_written_full for c in result.channels)


def test_half_written_in_order_is_found_by_chi_square():
    assert severity(analyze_stego(save(edited_photo()))) == Severity.INFO
    result = analyze_stego(save(embed(edited_photo(), 0.5, in_order=True)))
    assert severity(result) == Severity.HIGH
    assert 0.4 <= result.chi_embedded_share <= 0.6          # "the top half"
    assert "chi-square" in result.findings[0].detail


def test_half_scattered_is_found_by_rs():
    result = analyze_stego(save(embed(photo(), 0.5, in_order=False)))
    assert result.chi_embedded_share < stego.CHI_STRONG_SHARE  # no ordered part to see
    assert result.rs_estimate >= stego.RS_STRONG
    assert severity(result) == Severity.HIGH
    assert "RS analysis" in result.findings[0].detail


def test_a_quarter_scattered_is_at_least_medium():
    result = analyze_stego(save(embed(photo(), 0.3, in_order=False)))
    assert severity(result) in (Severity.MEDIUM, Severity.HIGH)


def test_rs_estimate_grows_with_the_hidden_share():
    estimates = [analyze_stego(save(embed(photo(), s, in_order=False))).rs_estimate for s in (0.0, 0.25, 0.5, 1.0)]
    assert estimates == sorted(estimates)
    assert abs(estimates[2] - 0.5) < 0.15


def test_bmp_and_tiff_are_tested():
    for fmt in ("BMP", "TIFF"):
        result = analyze_stego(save(embed(photo(), 1.0, in_order=True), fmt))
        assert result.applicable and severity(result) == Severity.HIGH, fmt


# ------------------------------------------------ 3. not tested, and why --
def test_jpeg_is_not_tested_but_planes_are_drawn():
    result = analyze_stego(save(embed(photo(), 1.0, in_order=True), "JPEG", quality=95))
    assert result.applicable is False
    assert "JPEG" in result.reason
    assert [f.title for f in result.findings] == ["Hidden-bit tests do not apply to this file"]
    assert severity(result) == Severity.INFO
    assert len(result.planes) == 6


def test_palette_image_is_not_tested():
    buffer = io.BytesIO()
    Image.fromarray(photo()).convert("P").save(buffer, "PNG")
    result = analyze_stego(buffer.getvalue())
    assert result.applicable is False and "palette" in result.reason


def test_tiny_image_is_not_tested():
    result = analyze_stego(save(photo()[:50, :50]))
    assert result.applicable is False and "too small" in result.reason


def test_broken_file():
    result = analyze_stego(b"not an image")
    assert result.applicable is False and result.findings == [] and result.planes == []


# ------------------------------------------------------- 4. the details --
def test_grey_image():
    grey = np.asarray(Image.fromarray(photo()).convert("L"))
    clean, written = analyze_stego(save(grey)), analyze_stego(save(embed(grey, 1.0, in_order=True)))
    assert [c.channel for c in clean.channels] == ["grey"] and len(clean.planes) == 2
    assert severity(clean) == Severity.INFO and severity(written) == Severity.HIGH


def test_bit_planes_are_small_black_and_white_pngs():
    big = np.repeat(np.repeat(photo(), 2, axis=0), 2, axis=1)      # 1280 x 960
    result = analyze_stego(save(big))
    assert [(p.channel, p.bit) for p in result.planes] == [
        ("red", 0), ("red", 1), ("green", 0), ("green", 1), ("blue", 0), ("blue", 1)]
    picture = Image.open(io.BytesIO(__import__("base64").b64decode(result.planes[0].image.split(",")[1])))
    assert picture.mode == "1" and max(picture.size) == stego.PLANE_MAX_SIDE


def test_big_images_are_sampled_by_rows(monkeypatch):
    monkeypatch.setattr(stego, "MAX_TEST_PIXELS", 100_000)
    result = analyze_stego(save(embed(photo(), 1.0, in_order=True)))
    assert result.sampled_rows_every == 4
    assert severity(result) == Severity.HIGH


def test_chi_curve_has_a_value_per_slice():
    channel = analyze_stego(save(photo())).channels[0]
    assert len(channel.chi_curve) == H * W // stego.CHI_MIN_SLICE        # 15 slices of 20,480
    assert all(0 <= p <= 1 for p in channel.chi_curve)


@pytest.mark.parametrize("written, share", [
    ([True] * 100, 1.0),
    ([False] * 100, 0.0),
    ([True] * 30 + [False] * 70, 0.3),
    ([False] * 3 + [True] * 97, 1.0),        # flat sky at the top: a few early misses are allowed
    ([True] + [False] * 99, 0.01),
])
def test_embedded_share(written, share):
    assert stego._embedded_share(written) == share


def test_smooth_histogram_is_not_called_written():
    # Counts that fall evenly (every pair AND every across-pair equal): a
    # smooth histogram, not hidden bits.
    values = np.repeat(np.arange(256, dtype=np.uint8), 40)
    p, written = stego._chi_window(values)
    assert p > 0.95 and written is False


def test_written_pairs_with_a_rough_histogram_are_called_written():
    # Pairs split like coin tosses (what message bits do), pairs of very
    # different sizes (a bumpy histogram).
    rng = np.random.default_rng(0)
    totals = rng.integers(40, 800, 128)
    evens = rng.binomial(totals, 0.5)
    counts = np.stack([evens, totals - evens], axis=1).ravel()
    values = np.repeat(np.arange(256, dtype=np.uint8), counts)
    p, written = stego._chi_window(values)
    assert p > 0.95 and written is True


def test_perfectly_equal_pairs_are_a_drawn_pattern():
    counts = np.random.default_rng(0).integers(20, 400, 128).repeat(2)   # every pair exactly equal
    assert stego._chi_window(np.repeat(np.arange(256, dtype=np.uint8), counts)) == (1.0, False)


def test_chi2_survival_matches_known_values():
    # P(chi-square, 10 degrees > 18.31) = 0.05 and > 2.56 = 0.99 (tables)
    assert abs(stego._chi2_survival(18.31, 10) - 0.05) < 0.01
    assert abs(stego._chi2_survival(2.56, 10) - 0.99) < 0.01
    assert stego._chi2_survival(0, 5) == 1.0


def test_flips():
    x = np.array([0, 1, 2, 3, 254, 255])
    assert stego._flip(x).tolist() == [1, 0, 3, 2, 255, 254]
    assert stego._flip_shifted(x).tolist() == [-1, 2, 1, 4, 253, 256]


def test_high_stego_finding_makes_the_verdict_malicious():
    findings = analyze_stego(save(embed(photo(), 1.0, in_order=True))).findings
    assert score_findings(findings).verdict == Verdict.MALICIOUS


def test_whole_analysis(client):
    data = save(embed(photo(), 1.0, in_order=True))
    response = client.post("/api/analyze", files={"file": ("photo.png", data, "image/png")})
    assert response.status_code == 200
    body = response.json()
    assert body["stego"]["applicable"] is True
    assert any(f["tool"] == "stego" and f["severity"] == "high" for f in body["findings"])
    assert body["verdict"] == "malicious"
