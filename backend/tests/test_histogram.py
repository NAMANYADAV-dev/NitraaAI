"""
test_histogram.py  -  tests for the histogram check (histogram.py).

WHAT IT CHECKS:
    1. Unedited lossless photos -> "Histogram is smooth", including a JPEG
       turned into a PNG and a plain brightness shift (+20, which moves the
       histogram without combing it).
    2. Brightness / contrast edits on a PNG leave a comb and are found as
       ONE LOW finding: levels stretch, contrast up 5 %, contrast down,
       gamma (both ways).
    3. JPEG hides the comb: clean AND edited JPEGs both say "JPEG saving
       hides this sign" - never "smooth", never a finding.
    4. Honest limits without false alarms: an edit followed by resizing.
    5. The four histograms (256 counts each) for the chart; big photos are
       read at every n-th pixel and the comb is still found.
    6. Clipping is only a note; a blown-out sky is still a photo.
    7. Drawings and screenshots are skipped; tiny or broken files are not
       applicable.
    8. Scoring: the LOW comb finding alone never makes the image
       "suspicious" or worse; the notes add nothing.
    9. /api/analyze runs it and returns its result in `histogram`.

    Test photos are made in memory: smooth "natural" texture plus a little
    grain, so the histogram is smooth like a camera's.
    Run with:   uv run pytest
"""

import io
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw

from app.schemas.analysis import Verdict
from app.schemas.finding import Severity
from app.services.forensics.histogram import analyze_histogram
from app.services.scoring import score_findings

SMOOTH = "Histogram is smooth"
ADJUSTED = "Brightness or contrast was adjusted after the photo was taken"
JPEG_HIDES = "JPEG saving hides this sign"
NOT_PHOTO = "Not a photo-like image"
CLIPPED = "Part of the photo is clipped"

W, H = 1000, 750


# ------------------------------------------------------------------ helpers --
@lru_cache
def natural(seed: int = 0) -> np.ndarray:
    """Texture made of noise at four sizes, plus grain; rounded to 8 bits."""
    rng = np.random.default_rng(seed)
    out = np.zeros((H, W, 3))
    for step, amount in ((64, 60), (16, 30), (4, 15), (1, 6)):
        small = rng.normal(0, 1, (H // step + 2, W // step + 2, 3))
        small = Image.fromarray(((small + 4) * 30).clip(0, 255).astype(np.uint8))
        big = np.asarray(small.resize((W + 2 * step, H + 2 * step), Image.Resampling.BICUBIC), float)
        out += (big[:H, :W] / 30 - 4) * amount
    out = (out + (120, 110, 90) + rng.normal(0, 2, out.shape)).clip(0, 255).round()
    out.flags.writeable = False            # cached: nobody may change it
    return out


def u8(photo: np.ndarray) -> np.ndarray:
    """What an 8-bit editor stores: rounded and kept inside 0-255."""
    return np.clip(photo, 0, 255).round()


def save(photo: np.ndarray, fmt: str = "PNG", quality: int = 90) -> bytes:
    buffer = io.BytesIO()
    options = {"quality": quality} if fmt == "JPEG" else {}
    Image.fromarray(u8(photo).astype(np.uint8)).save(buffer, fmt, **options)
    return buffer.getvalue()


def decoded(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), float)


PHOTO = natural()

# The usual edits, done on the finished 8-bit picture (where combs come from).
EDITS = {
    "levels stretch": lambda p: u8((p - 30) * 1.35),
    "contrast up 5 %": lambda p: u8((p - 128) * 1.05 + 128),
    "contrast down": lambda p: u8((p - 128) * 0.8 + 128),
    "gamma 0.7": lambda p: u8(255 * (p / 255) ** 0.7),
    "gamma 1.3": lambda p: u8(255 * (p / 255) ** 1.3),
}


def titles(result) -> list[str]:
    return [f.title for f in result.findings]


# ---------------------------------------------------------- unedited --
def test_unedited_photos_are_smooth():
    for name, photo in (
        ("photo", PHOTO),
        ("other photo", natural(1)),
        ("JPEG turned into PNG", decoded(save(PHOTO, "JPEG", 85))),
        ("brightness shift", u8(PHOTO + 20)),
    ):
        result = analyze_histogram(save(photo))
        assert result.applicable and result.photo_like, name
        assert not result.combed, name
        assert result.comb_visible is True
        assert titles(result) == [SMOOTH], name


# ------------------------------------------------------------- edits --
def test_brightness_and_contrast_edits_are_found():
    for name, edit in EDITS.items():
        result = analyze_histogram(save(edit(PHOTO)))
        assert result.combed, name
        assert titles(result) == [ADJUSTED], name
        assert all(c.comb_share >= 0.1 for c in result.channels), name


def test_comb_finding_is_low_with_its_numbers():
    result = analyze_histogram(save(EDITS["levels stretch"](PHOTO)))
    finding = result.findings[0]
    assert finding.tool == "histogram"
    assert finding.severity == Severity.LOW
    assert finding.evidence["channels"] == ["red", "green", "blue"]
    assert finding.evidence["gaps"] > 20                   # a stretch leaves gaps
    assert finding.evidence["comb_share"] > 0.5


# ------------------------------------------------------------- JPEG --
def test_jpeg_hides_the_comb_and_says_so():
    """Tests showed JPEG saving wipes the comb out completely, so a JPEG must
    never be called 'smooth' (it cannot be known) nor be flagged."""
    for name, photo in (("unedited", PHOTO), ("stretched", EDITS["levels stretch"](PHOTO))):
        result = analyze_histogram(save(photo, "JPEG", 95))
        assert result.comb_visible is False, name
        assert not result.combed, name
        assert titles(result) == [JPEG_HIDES], name


# ------------------------------------------------------- honest limits --
def test_edit_then_resize_gives_no_false_alarm():
    """Resizing averages pixels and fills the gaps: the edit can no longer be
    seen, and nothing else must be flagged instead."""
    edited = EDITS["levels stretch"](PHOTO).astype(np.uint8)
    smaller = np.asarray(Image.fromarray(edited).resize((W * 3 // 4, H * 3 // 4), Image.Resampling.LANCZOS), float)
    assert titles(analyze_histogram(save(smaller))) == [SMOOTH]


# ---------------------------------------------------------- chart data --
def test_histograms_for_the_chart():
    result = analyze_histogram(save(PHOTO))
    for counts in (result.red, result.green, result.blue, result.luminance):
        assert len(counts) == 256
        assert sum(counts) == result.pixels_read == W * H
    assert not result.sampled


def test_big_photo_is_sampled_and_still_checked():
    """Above 8 megapixels every 2nd pixel is read: exact values, no averaging,
    so the comb survives."""
    big = np.tile(EDITS["contrast up 5 %"](PHOTO), (4, 3, 1))     # 3000 x 3000 = 9 MP
    result = analyze_histogram(save(big))
    assert result.sampled
    assert result.pixels_read < 9_000_000
    assert result.combed


# ------------------------------------------------------------- clipping --
def test_blown_out_sky_is_a_photo_with_a_clipping_note():
    sky = np.array(PHOTO)
    sky[: H // 3] = 255                                    # a third pure white
    result = analyze_histogram(save(sky))
    assert result.photo_like
    assert result.highlights_clipped > 0.3
    assert titles(result) == [SMOOTH, CLIPPED]
    assert result.findings[1].severity == Severity.INFO


# --------------------------------------------------------- cannot check --
def test_drawings_and_screenshots_are_skipped():
    drawing = Image.new("RGB", (W, H), "white")
    pen = ImageDraw.Draw(drawing)
    for i in range(10):
        pen.rectangle([i * 80, i * 60, i * 80 + 200, i * 60 + 150], fill=(i * 25, 100, 255 - i * 25))
    screenshot = Image.new("RGB", (W, H), (245, 246, 250))
    pen = ImageDraw.Draw(screenshot)
    for i in range(25):
        pen.text((40, 30 + i * 28), f"Settings item {i}", fill=(30, 30, 40))
    screenshot.paste(Image.fromarray(PHOTO[:300, :400].astype(np.uint8)), (550, 200))   # small photo inside
    for name, picture in (("drawing", drawing), ("screenshot", screenshot)):
        result = analyze_histogram(save(np.asarray(picture, float)))
        assert result.photo_like is False, name
        assert titles(result) == [NOT_PHOTO], name
        assert len(result.luminance) == 256                # the chart still works


def test_tiny_and_broken_files():
    tiny = analyze_histogram(save(PHOTO[:40, :40]))
    assert not tiny.applicable and tiny.findings == []
    broken = analyze_histogram(b"\x89PNG\r\n\x1a\n not really a png")
    assert not broken.applicable and broken.findings == []


# ---------------------------------------------------------------- scoring --
def test_comb_alone_stays_a_hint():
    score = score_findings(analyze_histogram(save(EDITS["levels stretch"](PHOTO))).findings)
    assert score.verdict == Verdict.AUTHENTIC              # LOW alone never decides
    assert 0 < score.risk_score <= 24


def test_notes_add_nothing():
    for data in (save(PHOTO), save(PHOTO, "JPEG")):
        assert score_findings(analyze_histogram(data).findings).risk_score == 0


# -------------------------------------------------------------------- API --
def test_api_returns_the_histogram_result(client):
    upload = {"file": ("edited.png", save(EDITS["levels stretch"](PHOTO)), "image/png")}
    response = client.post("/api/analyze", files=upload)
    assert response.status_code == 200
    histogram = response.json()["histogram"]
    assert histogram["applicable"] is True and histogram["combed"] is True
    assert len(histogram["luminance"]) == 256
    assert any(f["tool"] == "histogram" and f["severity"] == "low" for f in response.json()["findings"])


def test_api_jpeg_says_the_comb_is_hidden(client):
    upload = {"file": ("photo.jpg", save(PHOTO, "JPEG"), "image/jpeg")}
    histogram = client.post("/api/analyze", files=upload).json()["histogram"]
    assert histogram["comb_visible"] is False
    assert [f["title"] for f in histogram["findings"]] == [JPEG_HIDES]
