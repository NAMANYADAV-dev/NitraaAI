"""
test_pca.py  -  tests for the PCA colour components view (pca.py).

WHAT IT CHECKS:
    1. The point of the tool: a patch with a tiny colour shift (as if
       pasted from a camera with another white balance), hard to see in
       the photo, stands out clearly in component 2.
    2. The maths: three components, biggest first, shares add up to 1,
       axes are unit length and at right angles to each other.
    3. Component 1 is the brightness picture, the right way round
       (brighter = lighter, not a negative).
    4. Mid-grey (128) is the photo's average colour.
    5. Grey and sepia JPEGs are flagged "almost no colour variation"; a
       dull colour photo is not. A single flat colour gives "not useful", no pictures.
    6. The pictures are in the photo's upright orientation (EXIF rotate
       flag applied), so the patch shows where it is in the photo.
    7. Big photos are shrunk; tiny or broken files are not applicable.
    8. It is a view only: its note never changes the score.
    9. /api/analyze runs it and returns its result in `pca`, and its note
       is never a reason for the verdict.

    The test photo is the one pca.py was tuned on: a smooth warm-to-cool
    scene with two discs and camera-like noise, and a 280 x 200 patch with
    +6 red / -5 blue and its own noise.
    Run with:   uv run pytest
"""

import base64
import io

import numpy as np
from PIL import Image

from app.schemas.analysis import Verdict
from app.services.forensics.pca import analyze_pca
from app.services.scoring import score_findings

W, H = 1200, 800
PATCH = (420, 620, 180, 460)        # y0, y1, x0, x1
READY = "Colour components ready"

yy, xx = np.mgrid[0:H, 0:W]


# ------------------------------------------------------------------ helpers --
def scene(shift: bool = True, seed: int = 0) -> np.ndarray:
    """A colour "photo" (H x W x 3, uint8), with the colour-shifted patch when `shift`."""
    rng = np.random.default_rng(seed)
    base = 70 + 90 * (xx / W) + 40 * np.sin(yy / 90) * np.cos(xx / 140)
    for cx, cy, r in ((300, 300, 120), (800, 500, 160)):
        base = np.where((xx - cx) ** 2 + (yy - cy) ** 2 < r * r, base + 50, base)
    tint = np.stack([1.05 + 0.1 * xx / W, np.ones_like(xx, float), 0.9 - 0.1 * xx / W], -1)
    rgb = base[..., None] * tint + rng.normal(0, 3, (H, W, 1)) + rng.normal(0, 1.2, (H, W, 3))
    if shift:
        y0, y1, x0, x1 = PATCH
        rgb[y0:y1, x0:x1, 0] += 6
        rgb[y0:y1, x0:x1, 2] -= 5
        rgb[y0:y1, x0:x1] += rng.normal(0, 2.5, (y1 - y0, x1 - x0, 3))
    return np.clip(rgb, 0, 255).astype(np.uint8)


def save(rgb: np.ndarray, fmt: str = "JPEG", exif: Image.Exif | None = None) -> bytes:
    buffer = io.BytesIO()
    options: dict = {"quality": 90} if fmt == "JPEG" else {}
    if exif is not None:
        options["exif"] = exif
    Image.fromarray(rgb).save(buffer, fmt, **options)
    return buffer.getvalue()


def picture(component) -> np.ndarray:
    """A component's grey picture as a float array."""
    assert component.image.startswith("data:image/webp;base64,")
    data = base64.b64decode(component.image.split(",", 1)[1])
    return np.asarray(Image.open(io.BytesIO(data)).convert("L"), dtype=np.float64)


def patch_contrast(component) -> float:
    """Mean grey inside the patch minus the mean just to its right (same rows)."""
    grey = picture(component)
    s = grey.shape[1] / W
    y0, y1, x0, x1 = (round(v * s) for v in PATCH)
    inside = grey[y0 + 5 : y1 - 5, x0 + 5 : x1 - 5]
    beside = grey[y0 + 5 : y1 - 5, x1 + 20 : x1 + 200]
    return float(inside.mean() - beside.mean())


# ----------------------------------------------------------- the point --
def test_colour_shifted_patch_stands_out_in_component_2():
    edited = analyze_pca(save(scene()))
    clean = analyze_pca(save(scene(shift=False)))
    # Edited: a big step in grey at the patch. Clean: the same spot is
    # just a little darker or lighter (the scene's own colour drift).
    assert abs(patch_contrast(edited.components[1])) > 40
    assert abs(patch_contrast(clean.components[1])) < 15


# --------------------------------------------------------------- maths --
def test_three_components_biggest_first():
    result = analyze_pca(save(scene()))
    assert result.applicable and len(result.components) == 3
    assert [c.number for c in result.components] == [1, 2, 3]
    shares = [c.variance_share for c in result.components]
    assert shares == sorted(shares, reverse=True)
    assert abs(sum(shares) - 1) < 1e-3
    axes = np.array([c.axis for c in result.components])
    assert np.allclose(axes @ axes.T, np.eye(3), atol=1e-3)     # unit length, at right angles


def test_component_1_is_brightness_the_right_way_round():
    rgb = scene()
    result = analyze_pca(save(rgb, "PNG"))
    grey = np.asarray(Image.fromarray(rgb).convert("L"), dtype=np.float64)
    first = picture(result.components[0])
    small = np.asarray(Image.fromarray(grey.astype(np.uint8)).resize(first.shape[::-1]), dtype=np.float64)
    assert np.corrcoef(first.ravel(), small.ravel())[0, 1] > 0.95   # positive: not a negative
    assert all(v > 0 for v in result.components[0].axis)          # "more of every channel"


def test_mid_grey_is_the_average_colour():
    result = analyze_pca(save(scene()))
    assert result.mean_colour is not None and len(result.mean_colour) == 3
    for component in result.components:
        assert abs(picture(component).mean() - 128) < 15


# ------------------------------------------------------ grey and flat --
def test_grey_and_sepia_are_flagged_but_a_dull_photo_is_not():
    grey = np.asarray(Image.fromarray(scene()).convert("L"))
    sepia = np.stack([grey * 1.0, grey * 0.85, grey * 0.65], -1).astype(np.uint8)
    for rgb in (np.stack([grey] * 3, -1), sepia):
        result = analyze_pca(save(rgb))
        assert result.grey_like, result.colour_left
        assert "almost no colour variation" in result.findings[0].detail
    dull = analyze_pca(save(scene()))
    assert not dull.grey_like and dull.colour_left > 3     # dull, but real colour


def test_single_flat_colour_is_not_useful():
    flat = np.zeros((200, 300, 3), np.uint8) + np.array([10, 120, 200], np.uint8)
    result = analyze_pca(save(flat, "PNG"))
    assert result.applicable and result.components == []
    assert [f.title for f in result.findings] == ["Colour components not useful"]


# ------------------------------------------------------------- orientation --
def test_pictures_follow_the_rotate_flag():
    """Stored sideways with "rotate 90" (orientation 6). Upright, the patch
    must show where it is in the upright photo."""
    stored = np.rot90(scene(), k=1).copy()               # stored turned left
    exif = Image.Exif()
    exif[0x0112] = 6                                     # "turn right to view"
    result = analyze_pca(save(stored, exif=exif))
    assert (result.analysed_width, result.analysed_height) == (W, H)
    assert abs(patch_contrast(result.components[1])) > 40


# ------------------------------------------------------------ sizes --
def test_big_photo_is_shrunk():
    big = np.asarray(Image.fromarray(scene()).resize((4000, 2667)))
    result = analyze_pca(save(big))
    assert result.downscaled and result.analysed_width == 1600
    assert all(max(picture(c).shape) <= 640 for c in result.components)


def test_tiny_and_broken_files():
    tiny = analyze_pca(save(np.full((20, 20, 3), 100, np.uint8), "PNG"))
    assert not tiny.applicable and tiny.findings == [] and tiny.components == []
    broken = analyze_pca(b"\xff\xd8\xff\xe0 not really a jpeg")
    assert not broken.applicable and broken.findings == []


# ---------------------------------------------------------------- scoring --
def test_view_never_changes_the_score():
    result = analyze_pca(save(scene()))
    assert [f.title for f in result.findings] == [READY]
    assert all(f.severity == "info" for f in result.findings)
    score = score_findings(result.findings)
    assert score.verdict == Verdict.AUTHENTIC and score.risk_score == 0


# -------------------------------------------------------------------- API --
def test_api_returns_the_pca_view(client):
    upload = {"file": ("patch.jpg", save(scene()), "image/jpeg")}
    response = client.post("/api/analyze", files=upload)
    assert response.status_code == 200
    pca = response.json()["pca"]
    assert pca["applicable"] is True
    assert [c["number"] for c in pca["components"]] == [1, 2, 3]
    assert all(c["image"].startswith("data:image/webp;base64,") for c in pca["components"])
    titles = [f["title"] for f in response.json()["findings"] if f["tool"] == "pca"]
    assert titles == [READY]


def test_api_pca_note_does_not_decide_the_verdict(client):
    upload = {"file": ("patch.jpg", save(scene()), "image/jpeg")}
    body = client.post("/api/analyze", files=upload).json()
    assert READY not in body["verdict_reasons"]
