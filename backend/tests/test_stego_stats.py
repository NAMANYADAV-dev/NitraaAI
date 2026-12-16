"""
test_stego_stats.py  -  tests for steganography engine 2, Statistical (stego_stats.py).

WHAT IT CHECKS:
    1. SPA measures the share of hidden bits: about 0 for a clean picture,
       and close to the real share for data hidden in 25 / 50 / 100 %.
    2. Shown, not scored: every finding is INFO, whatever SPA measures,
       and says plainly whether SPA agrees with stego.py's RS / chi-square.
    3. The ±1 test is shown, never scored (noisy clean pictures give low
       ratios too); not measured on pictures with few values.
    4. It runs exactly where stego.py runs its tests (not on JPEG).
    5. No false alarms on clean made-up pictures.
    6. Scoring: even 100 % hidden bits add no points through this engine
       (stego.py's own finding still decides).

    Run with:   .venv/Scripts/python.exe -m pytest tests/test_stego_stats.py
"""

import io

import numpy as np
import pytest
from PIL import Image

from app.schemas.analysis import Verdict
from app.schemas.finding import Finding, Severity
from app.services.forensics.stego import StegoResult, analyze_stego
from app.services.forensics.stego_stats import (
    StegoStatsResult,
    _finding,
    analyze_stego_stats,
    matching_ratio,
    spa_estimate,
)
from app.services.scoring import score_findings


def photo(h: int = 300, w: int = 400, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    base = [110 + 60 * np.sin(x / 37 + k) + 40 * np.cos(y / 29 - k) for k in range(3)]
    return np.clip(np.stack(base, -1) + rng.normal(0, 5, (h, w, 3)), 0, 255).astype(np.uint8)


def replace_bits(pixels: np.ndarray, share: float, seed: int = 0) -> np.ndarray:
    """LSB replacement: random message bits in `share` of the values, at random places."""
    rng = np.random.default_rng(seed)
    flat = pixels.copy().ravel()
    idx = rng.choice(flat.size, int(share * flat.size), replace=False)
    flat[idx] = (flat[idx] & 0xFE) | rng.integers(0, 2, idx.size, dtype=np.uint8)
    return flat.reshape(pixels.shape)


def png(pixels: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, "PNG")
    return buffer.getvalue()


def run(pixels: np.ndarray) -> tuple[StegoResult, StegoStatsResult]:
    data = png(pixels)
    stego = analyze_stego(data)
    return stego, analyze_stego_stats(data, stego)


def fake_stego(severity: Severity, rs: float = 0.0) -> StegoResult:
    return StegoResult(applicable=True, rs_estimate=rs,
                       findings=[Finding(tool="stego", severity=severity, title="t", detail="")])


def fake_stats(spa: float, ratio: float | None = 1.0) -> StegoStatsResult:
    return StegoStatsResult(applicable=True, spa_estimate=spa, mixed_estimate=spa, matching_ratio=ratio)


# --------------------------------------------------------------------- SPA --
@pytest.mark.parametrize("share, low, high", [(0.0, 0.0, 0.06), (0.25, 0.18, 0.36), (0.5, 0.40, 0.60), (1.0, 0.90, 1.0)])
def test_spa_tracks_the_hidden_share(share, low, high):
    channel = replace_bits(photo(), share)[..., 1]
    assert low <= spa_estimate(channel) <= high


def test_spa_on_tiny_or_flat_input_is_zero():
    assert spa_estimate(np.zeros((10, 1), np.uint8)) == 0.0
    assert spa_estimate(np.zeros((50, 50), np.uint8)) == 0.0


# --------------------------------------------------------- full engine runs --
def test_clean_picture_gives_info_that_agrees():
    stego, stats = run(photo())
    assert stats.applicable and stats.spa_estimate < 0.06
    finding = stats.findings[0]
    assert finding.severity == "info" and "agrees" in finding.detail
    assert len(stats.channels) == 3 and all(c.matching_ratio is not None for c in stats.channels)


def test_heavy_hiding_is_seen_and_agrees_with_stego():
    # 100 % replaced: stego.py says HIGH; SPA sees it too (INFO, no points).
    stego, stats = run(replace_bits(photo(), 1.0))
    assert stego.findings[0].severity == "high"
    assert stats.spa_estimate > 0.9
    assert stats.findings[0].severity == "info" and "it also sees" in stats.findings[0].detail
    assert stats.mixed_estimate == pytest.approx(max(c.mixed_estimate for c in stats.channels))


def test_jpeg_is_skipped_like_stego():
    buffer = io.BytesIO()
    Image.fromarray(photo()).save(buffer, "JPEG", quality=95)
    data = buffer.getvalue()
    stats = analyze_stego_stats(data, analyze_stego(data))
    assert not stats.applicable and stats.findings == []


# ----------------------------------------------- shown, never scored --
@pytest.mark.parametrize("spa, stego_severity, words", [
    (0.5, Severity.HIGH, "it also sees changed lowest bits"),
    (0.01, Severity.INFO, "it sees nothing unusual either"),
    (0.5, Severity.INFO, "sees more changed lowest bits than"),
    (0.01, Severity.MEDIUM, "does not see the changed lowest bits"),
])
def test_always_info_and_says_whether_it_agrees(spa, stego_severity, words):
    finding = _finding(fake_stats(spa), fake_stego(stego_severity))
    assert finding.severity == "info" and words in finding.detail
    assert "do not change the score yet" in finding.detail


# --------------------------------------------------------------- ±1 test --
@pytest.mark.parametrize("ratio", [0.5, 0.7, 0.9])
def test_the_plus_minus_one_ratio_is_never_scored(ratio):
    finding = _finding(fake_stats(0.01, ratio=ratio), fake_stego(Severity.INFO))
    assert finding.severity == "info" and f"{ratio:.2f}" in finding.detail


def test_noisy_clean_pictures_do_give_low_ratios():
    # Why it is not scored: even sensor-like noise smooths the histogram.
    _, stats = run(photo(seed=1))
    assert stats.matching_ratio is not None and stats.matching_ratio < 0.82


def test_matching_ratio_needs_enough_values():
    posterised = (photo()[..., 0] // 32 * 32).astype(np.uint8)   # 8 values
    assert matching_ratio(posterised) is None
    assert matching_ratio(photo()[..., 0]) is not None


# -------------------------------------------------------- no false alarms --
def _gradient() -> np.ndarray:
    ramp = np.tile(np.linspace(0, 255, 400).astype(np.uint8), (300, 1))
    return np.stack([ramp, np.flipud(ramp.T[:300, :300]).repeat(2, 1)[:, :400], ramp], -1)


@pytest.mark.parametrize("name, pixels", [
    ("photo 1", photo(seed=1)), ("photo 2", photo(seed=2)), ("photo 3", photo(240, 320, seed=3)),
    ("big photo", photo(900, 1200, seed=4)), ("smooth gradient", _gradient()),
])
def test_clean_pictures_give_no_alarm(name, pixels):
    _, stats = run(pixels)
    assert [f.severity for f in stats.findings] == ["info"], name


# ---------------------------------------------------------------- scoring --
def test_it_adds_no_points_even_for_heavy_hiding():
    _, stats = run(replace_bits(photo(), 1.0))
    assert score_findings(stats.findings).risk_score == 0
    assert score_findings(stats.findings).verdict == Verdict.AUTHENTIC
