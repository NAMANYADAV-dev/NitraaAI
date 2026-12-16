"""
test_stego_frequency.py  -  tests for steganography engine 4, Frequency (stego_frequency.py).

WHAT IT CHECKS:
    1. The numbers come back: the DCT + table read gives whole numbers
       (tiny residual) on grey and colour JPEGs.
    2. JSteg is found: data written into the lowest bit of the numbers
       from the start (as JSteg does) gives an equalised share and a
       HIGH finding (MEDIUM for a short part).
    3. No false alarm on clean JPEGs (grey and colour, quality 60-95).
    4. The F5 estimate is shown only: never more than INFO.
    5. Not run on PNG; very high quality (numbers not exact) is skipped;
       broken files do not crash.
    6. Scoring: its HIGH counts as a hiding tool (malicious).

    Stego JPEGs are made for real: read the cover's numbers, change them,
    turn them back into pixels and save with the same table.
    Run with:   .venv/Scripts/python.exe -m pytest tests/test_stego_frequency.py
"""

import io

import numpy as np
import pytest
from PIL import Image

from app.schemas.analysis import Verdict
from app.services.forensics.stego_frequency import DCT, _finding, analyze_stego_frequency, dct_blocks
from app.services.scoring import score_findings


def picture(h: int = 480, w: int = 640, seed: int = 1) -> Image.Image:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    arr = np.stack([110 + 60 * np.sin(x / 37 + k) + 40 * np.cos(y / 29 - k) for k in range(3)], -1)
    return Image.fromarray(np.clip(arr + rng.normal(0, 6, arr.shape), 0, 255).astype(np.uint8))


def jpeg(img: Image.Image, **options) -> bytes:
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", **options)
    return buffer.getvalue()


def jsteg_jpeg(share: float, quality: int = 80, seed: int = 0) -> bytes:
    """A grey JPEG whose numbers carry random message bits in their lowest bit,
    written in order from the first block, in `share` of the usable numbers."""
    cover = jpeg(picture().convert("L"), quality=quality)
    img = Image.open(io.BytesIO(cover))
    table = np.array(img.quantization[0], float).reshape(8, 8)
    y = np.asarray(img, float)
    h, w = y.shape[0] // 8 * 8, y.shape[1] // 8 * 8
    coef = np.round(dct_blocks(y[:h, :w]) / table).astype(np.int64)
    ac = coef.reshape(-1, 64)[:, 1:]
    usable = np.argwhere((ac != 0) & (ac != 1))[: int(share * np.count_nonzero((ac != 0) & (ac != 1)))]
    bits = np.random.default_rng(seed).integers(0, 2, len(usable))
    values = ac[usable[:, 0], usable[:, 1]]
    ac[usable[:, 0], usable[:, 1]] = (values & ~1) | bits
    pixels = (DCT.T @ (coef * table) @ DCT).reshape(h // 8, w // 8, 8, 8).swapaxes(1, 2).reshape(h, w) + 128
    out = Image.fromarray(np.clip(np.round(pixels), 0, 255).astype(np.uint8), "L")
    return jpeg(out, qtables=[[int(v) for v in table.ravel()]])


# ----------------------------------------------------------- the numbers --
@pytest.mark.parametrize("mode", ["L", "RGB"])
def test_numbers_come_back_whole(mode):
    result = analyze_stego_frequency(jpeg(picture().convert(mode), quality=85))
    assert result.applicable and result.residual is not None and result.residual < 0.15
    assert result.blocks_tested == (480 // 8) * (640 // 8)


# ------------------------------------------------------------------ JSteg --
@pytest.mark.parametrize("share", [0.5, 1.0])
def test_jsteg_is_found(share):
    result = analyze_stego_frequency(jsteg_jpeg(share))
    assert result.jsteg_share >= 0.3
    assert result.findings[0].severity == "high"
    assert result.findings[0].title == "Data hidden in the JPEG's compressed numbers"
    assert len(result.jsteg_curve) == 20


def test_short_part_is_medium():
    finding = _finding(analyze_stego_frequency(jsteg_jpeg(0.0)).model_copy(update={"jsteg_share": 0.05}))
    assert finding.severity == "medium"


# -------------------------------------------------------- no false alarms --
@pytest.mark.parametrize("mode, quality, seed", [
    ("L", 60, 1), ("L", 75, 2), ("L", 90, 3), ("RGB", 70, 4), ("RGB", 85, 5), ("RGB", 95, 6),
])
def test_clean_jpegs_give_no_alarm(mode, quality, seed):
    result = analyze_stego_frequency(jpeg(picture(seed=seed).convert(mode), quality=quality))
    assert result.applicable and result.jsteg_share == 0.0
    assert [f.severity for f in result.findings] == ["info"]


def test_f5_estimate_is_shown_never_scored():
    result = analyze_stego_frequency(jpeg(picture(), quality=80))
    assert result.f5_estimate is not None
    for value in (-0.5, 0.5, 0.95):
        finding = _finding(result.model_copy(update={"f5_estimate": value}))
        assert finding.severity == "info" and f"{value:.2f}" in finding.detail


# ------------------------------------------------------------ not applicable --
def test_png_is_not_tested():
    buffer = io.BytesIO()
    picture().save(buffer, "PNG")
    result = analyze_stego_frequency(buffer.getvalue())
    assert not result.applicable and result.reason is None and result.findings == []


def test_quality_100_is_skipped_or_clean():
    result = analyze_stego_frequency(jpeg(picture(), quality=100))
    assert [f.severity for f in result.findings] in ([], ["info"])
    if not result.applicable:
        assert "could not be read back exactly" in result.reason


def test_tiny_and_broken_files():
    assert analyze_stego_frequency(jpeg(picture(32, 32))).reason == "The image is too small to measure."
    assert analyze_stego_frequency(jpeg(picture())[:500]).applicable is False
    assert analyze_stego_frequency(b"nope").applicable is False


# ---------------------------------------------------------------- scoring --
def test_jsteg_makes_the_verdict_malicious():
    findings = analyze_stego_frequency(jsteg_jpeg(1.0)).findings
    assert score_findings(findings).verdict == Verdict.MALICIOUS
