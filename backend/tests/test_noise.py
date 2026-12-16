"""
test_noise.py  -  tests for the noise (sensor grain) check (noise.py) and
how the scoring engine uses it.

WHAT IT CHECKS:
    1. Clean grainy photos (several qualities and grain levels) -> "Grain is
       even", never a smooth-area finding.
    2. Edits that remove grain are found, with a marker on them:
         a blurred ("healed") patch of sky      -> found, MEDIUM when large
         a small 100 px heal                    -> found
         a patch pasted from a clean picture    -> found (JPEG and PNG)
    3. No guessing when there is nothing to compare:
         a drawing with no grain                -> "Too little grain"
         phone-style smoothing of flat areas    -> no smooth-area finding
         mostly pure white                      -> "Too little usable area"
         tiny or unreadable image               -> not applicable, no crash
    4. The noise map is a PNG data URL, and markers are in the photo's
       upright orientation (EXIF "rotate me" flag applied).
    5. Scoring: a MEDIUM noise finding plus MEDIUM editing evidence from
       another tool makes it "manipulated".

    Test photos are made in memory: a simple landscape plus sensor-like
    grain that grows with brightness (like real shot noise).
    Run with:   uv run pytest
"""

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from app.schemas.analysis import Verdict
from app.schemas.finding import Finding, Severity
from app.services.forensics.noise import analyze_noise
from app.services.scoring import score_findings

EVEN = "Grain is even across the image"
TOO_LITTLE = "Too little grain to compare"
SMOOTH = "Area with unusually little grain"

W, H = 1600, 1200


# ------------------------------------------------------------------ helpers --
def landscape() -> np.ndarray:
    """Sky gradient, grass with fine texture, a house and a sun (no grain yet)."""
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=(90 + y * 100 // H, 140 + y * 60 // H, 200 - y * 80 // H))
    d.rectangle([0, int(H * 0.65), W, H], fill=(70, 110, 60))
    d.rectangle([int(W * 0.15), int(H * 0.40), int(W * 0.35), int(H * 0.70)], fill=(150, 80, 60))
    d.ellipse([int(W * 0.70), int(H * 0.10), int(W * 0.82), int(H * 0.26)], fill=(250, 220, 120))
    scene = np.asarray(img, dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    grass = np.zeros_like(scene)
    grass[int(H * 0.65):] = (14 * np.sin(xx / 5.0) * np.cos(yy / 7.0))[int(H * 0.65):, :, None]
    return scene + grass


SCENE = landscape()


def with_grain(scene: np.ndarray, strength: float = 1.0, seed: int = 0) -> np.ndarray:
    """Sensor-like grain: brighter areas get a little more (shot noise)."""
    rng = np.random.default_rng(seed)
    sigma = strength * (1.5 + 0.35 * np.sqrt(np.clip(scene, 0, 255)))
    return np.clip(scene + rng.normal(0, 1, scene.shape) * sigma, 0, 255)


def blur_area(photo: np.ndarray, top: int, bottom: int, left: int, right: int, radius: float = 4) -> np.ndarray:
    edited = photo.copy()
    patch = Image.fromarray(photo[top:bottom, left:right].astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
    edited[top:bottom, left:right] = np.asarray(patch, dtype=np.float32)
    return edited


def save(photo: np.ndarray, fmt: str = "JPEG", quality: int = 92, exif: Image.Exif | None = None) -> bytes:
    buffer = io.BytesIO()
    options = {"quality": quality} if fmt == "JPEG" else {}
    if exif is not None:
        options["exif"] = exif
    Image.fromarray(photo.astype(np.uint8)).save(buffer, fmt, **options)
    return buffer.getvalue()


def smooth_findings(result) -> list[Finding]:
    return [f for f in result.findings if f.title.startswith(SMOOTH)]


CLEAN = with_grain(SCENE)


# ---------------------------------------------------------- clean photos --
def test_clean_photos_have_even_grain():
    for photo, quality in (
        (CLEAN, 92),
        (CLEAN, 75),
        (with_grain(SCENE, seed=2), 85),
        (with_grain(SCENE, strength=0.5), 92),   # a cleaner camera
    ):
        result = analyze_noise(save(photo, quality=quality))
        assert result.applicable
        assert [f.title for f in result.findings] == [EVEN], quality
        assert result.hotspots == []


def test_noise_map_is_a_webp():
    result = analyze_noise(save(CLEAN))
    assert result.image.startswith("data:image/webp;base64,")
    assert result.typical_noise > 1
    assert result.square_size >= 16


# ------------------------------------------------------------------ edits --
def test_healed_sky_is_found_where_it_is():
    healed = blur_area(CLEAN, 150, 400, 300, 700)          # rows, then columns
    result = analyze_noise(save(healed))
    found = smooth_findings(result)
    assert len(found) == 1
    assert found[0].severity == Severity.MEDIUM            # large and grain-free
    marker = found[0].evidence["marker"]
    assert 300 / W < marker["x"] < 700 / W and 150 / H < marker["y"] < 400 / H


def test_small_heal_is_found():
    healed = blur_area(CLEAN, 200, 300, 900, 1000, radius=5)
    found = smooth_findings(analyze_noise(save(healed)))
    assert len(found) == 1
    marker = found[0].evidence["marker"]
    assert 850 / W < marker["x"] < 1050 / W and 150 / H < marker["y"] < 350 / H


def test_patch_pasted_from_a_clean_picture_is_found():
    pasted = CLEAN.copy()
    pasted[480:840, 240:560] = SCENE[480:840, 240:560]     # no grain in the patch
    for fmt in ("JPEG", "PNG"):
        found = smooth_findings(analyze_noise(save(pasted, fmt)))
        assert found, fmt
        marker = found[0].evidence["marker"]
        assert 240 / W < marker["x"] < 560 / W and 480 / H < marker["y"] < 840 / H


# ------------------------------------------------------- nothing to compare --
def test_drawing_without_grain():
    result = analyze_noise(save(SCENE, "PNG"))
    assert [f.title for f in result.findings] == [TOO_LITTLE]


def test_phone_style_smoothing_gives_no_smooth_area():
    """Phones smooth flat areas and keep detailed ones. That must not be
    blamed on one area."""
    grey = Image.fromarray(SCENE.mean(axis=2).astype(np.uint8))
    edges = np.asarray(grey.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(6)), np.float32)
    flat = np.clip(1 - edges / 6.0, 0, 1)[..., None]
    for strength in (1.0, 2.5):
        smoothed = np.asarray(Image.fromarray(CLEAN.astype(np.uint8)).filter(ImageFilter.GaussianBlur(strength)), np.float32)
        phone = CLEAN * (1 - flat) + smoothed * flat
        assert smooth_findings(analyze_noise(save(phone, quality=88))) == [], strength


def test_mostly_white_image():
    white = np.full((H, W, 3), 255.0)
    white[:100, :100] = 120
    result = analyze_noise(save(white, "PNG"))
    assert [f.title for f in result.findings] == ["Too little usable area to compare grain"]


def test_tiny_and_broken_images():
    tiny = analyze_noise(save(CLEAN[:40, :40]))
    assert not tiny.applicable and tiny.findings == []
    broken = analyze_noise(b"\xff\xd8\xff\xe0 not really a jpeg")
    assert not broken.applicable and broken.findings == []


# ------------------------------------------------------------- orientation --
def test_markers_follow_the_rotate_flag():
    """Stored sideways with "rotate 90" (orientation 6): the browser shows it
    upright, so the marker must be where the patch is in the UPRIGHT photo."""
    healed = blur_area(CLEAN, 150, 400, 300, 700)
    stored = np.rot90(healed, k=1).copy()                  # stored turned left
    exif = Image.Exif()
    exif[0x0112] = 6                                       # "turn right to view"
    found = smooth_findings(analyze_noise(save(stored, exif=exif)))
    marker = found[0].evidence["marker"]
    assert 300 / W < marker["x"] < 700 / W and 150 / H < marker["y"] < 400 / H


# ---------------------------------------------------------------- scoring --
def test_noise_agreeing_with_another_tool_is_manipulated():
    healed = blur_area(CLEAN, 150, 400, 300, 700)
    noise = smooth_findings(analyze_noise(save(healed)))
    other = Finding(tool="metadata", severity=Severity.MEDIUM, title="Saved by editing software: GIMP", detail="")
    score = score_findings(noise + [other])
    assert score.verdict == Verdict.MANIPULATED


def test_one_low_noise_hint_alone_is_not_manipulated():
    healed = blur_area(CLEAN, 200, 300, 900, 1000, radius=5)
    noise = smooth_findings(analyze_noise(save(healed)))
    assert noise[0].severity == Severity.LOW
    assert score_findings(noise).verdict == Verdict.AUTHENTIC
