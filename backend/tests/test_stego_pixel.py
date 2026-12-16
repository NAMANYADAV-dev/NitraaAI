"""
test_stego_pixel.py  -  tests for steganography engine 1, Pixel (stego_pixel.py).

WHAT IT CHECKS:
    1. It READS what we hid: a text message, a ZIP file, program code, with
       or without a 4-byte length first, in many ways (channels, 1 or 2
       bits, rows or columns, highest or lowest bit first, alpha, grey).
    2. NO FALSE ALARMS: a noisy photo-like picture, a smooth gradient (whose
       low bits can repeat like "UUUU"), flat black and flat white give no
       hit, only the INFO "nothing could be read".
    3. It does not run on JPEG or palette images.
    4. Scoring: a hidden file is HIGH from a hiding tool (malicious), a
       hidden message MEDIUM (suspicious).

    Everything is hidden by `hide()` below, the exact reverse of read_bits.
    Run with:   .venv/Scripts/python.exe -m pytest tests/test_stego_pixel.py
"""

import io
import math
import zipfile

import numpy as np
import pytest
from PIL import Image

from app.schemas.analysis import Verdict
from app.services.forensics.stego_pixel import (
    ALPHA_SETS,
    GREY_SETS,
    RGB_SETS,
    analyze_stego_pixel,
    read_bits,
    readable_text,
)
from app.services.scoring import score_findings

MESSAGE = b"Meet me at the old bridge at nine, bring the documents and tell no one about this."


# ------------------------------------------------------------------ helpers --
def photo(h: int = 240, w: int = 320, channels: int = 3, seed: int = 1) -> np.ndarray:
    """A photo-like picture: soft shapes plus sensor-like noise."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    base = [110 + 60 * np.sin(x / 37 + k) + 40 * np.cos(y / 29 - k) for k in range(channels)]
    arr = np.stack(base, -1) + rng.normal(0, 5, (h, w, channels))
    return np.clip(arr, 0, 255).astype(np.uint8)


def hide(pixels: np.ndarray, payload: bytes, channels: tuple[int, ...], bits: int = 1,
         order: str = "rows", bit_order: str = "msb") -> np.ndarray:
    """Write `payload` into the lowest bits: the exact reverse of read_bits."""
    out = pixels.copy()
    h, w, c = out.shape
    stream = np.unpackbits(np.frombuffer(payload, np.uint8), bitorder="big" if bit_order == "msb" else "little")
    stream = np.concatenate([stream, np.zeros((-len(stream)) % bits, np.uint8)])
    groups = stream.reshape(-1, bits)
    values = sum(groups[:, i].astype(np.uint8) << (bits - 1 - i) for i in range(bits))

    view = out.transpose(1, 0, 2) if order == "columns" else out
    flat = view.reshape(-1, c).copy()
    n_pixels = math.ceil(len(values) / len(channels))
    block = flat[:n_pixels][:, list(channels)].reshape(-1)
    mask = np.uint8(0xFF ^ ((1 << bits) - 1))
    block[: len(values)] = (block[: len(values)] & mask) | values
    flat[:n_pixels, list(channels)] = block.reshape(n_pixels, len(channels))
    rebuilt = flat.reshape(view.shape)
    return rebuilt.transpose(1, 0, 2) if order == "columns" else rebuilt


def png(pixels: np.ndarray) -> bytes:
    mode = {1: "L", 3: "RGB", 4: "RGBA"}[pixels.shape[2]]
    img = Image.fromarray(pixels[..., 0] if mode == "L" else pixels, mode)
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


def a_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("secret.txt", "the plans are in the safe")
    return buffer.getvalue()


# ----------------------------------------------------------- reading back --
def test_read_bits_reverses_hide():
    pixels = hide(photo(), MESSAGE, RGB_SETS["rgb"])
    assert read_bits(pixels, RGB_SETS["rgb"], 1, "rows", "msb", len(MESSAGE)) == MESSAGE


def test_hidden_text_message_is_read():
    result = analyze_stego_pixel(png(hide(photo(), MESSAGE, RGB_SETS["rgb"])))
    assert result.applicable
    hit = result.hits[0]
    assert (hit.kind, hit.channels, hit.bits, hit.order, hit.bit_order) == ("text", "rgb", 1, "rows", "msb")
    assert hit.preview.startswith("Meet me at the old bridge")
    finding = result.findings[0]
    assert finding.severity == "medium"
    assert "bit 0 of red, green and blue, row by row, highest bit first" in finding.detail


def test_hidden_zip_file_is_read():
    result = analyze_stego_pixel(png(hide(photo(), a_zip(), RGB_SETS["rgb"])))
    assert result.hits[0].kind.startswith("ZIP archive")
    assert result.findings[0].severity == "high"
    assert result.findings[0].title.startswith("A ZIP archive")


def test_hidden_code_counts_as_code():
    code = b"<?php system($_GET['cmd']); echo 'this page has been taken over by someone'; ?>"
    result = analyze_stego_pixel(png(hide(photo(), code, RGB_SETS["rgb"])))
    assert result.hits[0].kind == "code"
    assert result.findings[0].severity == "high"
    assert result.findings[0].title == "Program code is hidden in the lowest pixel bits"


def test_length_prefix_is_skipped():
    payload = len(MESSAGE).to_bytes(4, "big") + MESSAGE
    hit = analyze_stego_pixel(png(hide(photo(), payload, RGB_SETS["rgb"]))).hits[0]
    assert (hit.kind, hit.offset) == ("text", 4)
    assert "after a 4-byte length" in analyze_stego_pixel(png(hide(photo(), payload, RGB_SETS["rgb"])))\
        .findings[0].detail


@pytest.mark.parametrize("channels, bits, order, bit_order", [
    ("bgr", 1, "rows", "msb"),
    ("rgb", 1, "columns", "msb"),
    ("rgb", 1, "rows", "lsb"),
    ("rgb", 2, "rows", "msb"),
    ("g", 1, "rows", "msb"),
    ("b", 2, "columns", "lsb"),
])
def test_every_way_of_reading(channels, bits, order, bit_order):
    pixels = hide(photo(), MESSAGE, RGB_SETS[channels], bits, order, bit_order)
    result = analyze_stego_pixel(png(pixels))
    best = max((h for h in result.hits if h.kind == "text"), key=lambda h: h.length)
    assert (best.channels, best.bits, best.order, best.bit_order) == (channels, bits, order, bit_order)
    assert best.preview.startswith("Meet me")
    assert "Meet me" in result.findings[0].detail       # the finding reports the real way


def test_a_shadow_never_wins_over_the_real_message():
    # Hidden in 2 bits; reading only bit 0 gives letter-like half-text.
    pixels = hide(photo(), MESSAGE, RGB_SETS["b"], 2, "columns", "lsb")
    result = analyze_stego_pixel(png(pixels))
    assert len([h for h in result.hits if h.kind == "text"]) >= 2   # the shadow is seen ...
    assert "Meet me at the old bridge" in result.findings[0].detail  # ... but the real one is reported


def test_alpha_channel_is_read():
    pixels = photo(channels=4)
    pixels[..., 3] = 255
    hit = analyze_stego_pixel(png(hide(pixels, MESSAGE, ALPHA_SETS["a"]))).hits[0]
    assert (hit.kind, hit.channels) == ("text", "a")


def test_grey_image_is_read():
    pixels = photo(channels=1)
    hit = analyze_stego_pixel(png(hide(pixels, MESSAGE, GREY_SETS["grey"]))).hits[0]
    assert (hit.kind, hit.channels) == ("text", "grey")


# ---------------------------------------------------------- no false alarms --
def _gradient() -> np.ndarray:
    ramp = np.tile(np.linspace(0, 255, 320).astype(np.uint8), (240, 1))
    return np.stack([ramp, ramp, ramp], -1)


@pytest.mark.parametrize("name, pixels", [
    ("noisy photo", photo(seed=7)),
    ("smooth gradient", _gradient()),
    ("flat black", np.zeros((240, 320, 3), np.uint8)),
    ("flat white", np.full((240, 320, 3), 255, np.uint8)),
    ("photo with alpha", np.dstack([photo(), np.full((240, 320), 255, np.uint8)])),
])
def test_clean_pictures_give_no_hit(name, pixels):
    result = analyze_stego_pixel(png(pixels))
    assert result.applicable and result.hits == [], name
    assert [f.severity for f in result.findings] == ["info"]


def test_text_rules_reject_repeats_and_noise():
    assert readable_text(b"U" * 200) is None                       # a gradient's low bits
    assert readable_text(b"!@#$%^&*()_+{}|:<>?~" * 3) is None      # printable, but no words
    assert readable_text(b"short text\x00") is None                 # too short
    assert readable_text(MESSAGE) is not None


def test_ways_tried():
    # bits (1, 2) x channel sets x order (rows, columns) x bit order (msb, lsb)
    assert analyze_stego_pixel(png(photo())).ways_tried == 2 * len(RGB_SETS) * 2 * 2      # 40
    assert analyze_stego_pixel(png(photo(channels=4))).ways_tried == 2 * 7 * 2 * 2       # 56
    assert analyze_stego_pixel(png(photo(channels=1))).ways_tried == 2 * 1 * 2 * 2       # 8


def test_long_preview_ends_with_an_ellipsis():
    hit = analyze_stego_pixel(png(hide(photo(), MESSAGE, RGB_SETS["rgb"]))).hits[0]
    assert len(hit.preview) == 80 and hit.preview.endswith("…")


# ------------------------------------------------------------- not applicable --
def test_jpeg_is_not_read():
    buffer = io.BytesIO()
    Image.fromarray(photo()).save(buffer, "JPEG", quality=95)
    result = analyze_stego_pixel(buffer.getvalue())
    assert not result.applicable and "JPEG" in result.reason and result.findings == []


def test_palette_png_is_not_read():
    buffer = io.BytesIO()
    Image.fromarray(photo()).convert("P").save(buffer, "PNG")
    result = analyze_stego_pixel(buffer.getvalue())
    assert not result.applicable and "palette" in result.reason


def test_not_an_image_is_ignored():
    assert analyze_stego_pixel(b"not an image").applicable is False


# ----------------------------------------------------------------- scoring --
def test_hidden_file_makes_the_verdict_malicious():
    findings = analyze_stego_pixel(png(hide(photo(), a_zip(), RGB_SETS["rgb"]))).findings
    assert score_findings(findings).verdict == Verdict.MALICIOUS


def test_hidden_message_makes_the_verdict_suspicious():
    findings = analyze_stego_pixel(png(hide(photo(), MESSAGE, RGB_SETS["rgb"]))).findings
    assert score_findings(findings).verdict == Verdict.SUSPICIOUS
