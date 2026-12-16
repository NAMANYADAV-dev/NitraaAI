"""
test_luminance_gradient.py  -  tests for the luminance gradient view
(luminance_gradient.py).

WHAT IT CHECKS:
    1. The colours mean what the website's colour wheel says: brightness
       rising to the right = red, up = hue 0.25, left = cyan (0.5),
       down = hue 0.75.
    2. The point of the tool: in a scene with balls lit from the left and
       one "pasted" ball lit from the right, the pasted ball gets clearly
       different colours.
    3. Flat areas stay dark; an almost flat picture says so.
    4. The picture is in the photo's upright orientation (EXIF "rotate me"
       flag applied), so it lines up with the photo in the slider.
    5. Big photos are shrunk to 1600 px for the maths and 640 px for the
       picture; tiny or broken files are not applicable.
    6. It is a view only: its note never changes the score.
    7. /api/analyze runs it and returns its result in `luminance_gradient`,
       and the whole analysis of a clean photo stays "authentic".

    The picture is read back from its PNG data URL and its colours are
    measured with colorsys (hue 0-1, brightness 0-1).
    Run with:   uv run pytest
"""

import base64
import colorsys
import io

import numpy as np
from PIL import Image

from app.schemas.analysis import Verdict
from app.services.forensics.luminance_gradient import analyze_luminance_gradient
from app.services.scoring import score_findings

W, H = 1200, 800
READY = "Light direction view ready"

yy, xx = np.mgrid[0:H, 0:W]


# ------------------------------------------------------------------ helpers --
def save(grey: np.ndarray, fmt: str = "PNG", exif: Image.Exif | None = None) -> bytes:
    buffer = io.BytesIO()
    options = {"exif": exif} if exif is not None else {}
    Image.fromarray(np.clip(grey, 0, 255).round().astype(np.uint8)).convert("RGB").save(buffer, fmt, **options)
    return buffer.getvalue()


def picture(result) -> np.ndarray:
    """The gradient picture as an RGB array."""
    assert result.image.startswith("data:image/webp;base64,")
    data = base64.b64decode(result.image.split(",", 1)[1])
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.float64)


def colour_at(result, x: float, y: float, size: int = 7) -> tuple[float, float]:
    """(hue, brightness) of the picture around a point given as 0-1 of the photo.
    RGB is averaged first, then turned into hue (averaging hues breaks at red)."""
    rgb = picture(result)
    h, w = rgb.shape[:2]
    r, c = int(y * h), int(x * w)
    patch = rgb[max(0, r - size) : r + size, max(0, c - size) : c + size].reshape(-1, 3).mean(axis=0) / 255
    hue, _, value = colorsys.rgb_to_hsv(*patch)
    return hue, value


def hue_distance(a: float, b: float) -> float:
    """Distance on the colour wheel (0.95 and 0.05 are 0.1 apart)."""
    d = abs(a - b) % 1.0
    return min(d, 1 - d)


def ramp(direction: str) -> np.ndarray:
    """A picture whose brightness rises steadily towards one side."""
    return {
        "right": 40 + 170 * xx / W,
        "left": 210 - 170 * xx / W,
        "up": 210 - 170 * yy / H,
        "down": 40 + 170 * yy / H,
    }[direction]


def spheres() -> np.ndarray:
    """Two balls lit from the upper LEFT, a third ("pasted") lit from the upper RIGHT."""
    grey = np.full((H, W), 90.0)
    for cx, light in ((250, (-0.7, -0.3, 0.65)), (600, (-0.7, -0.3, 0.65)), (950, (0.7, -0.3, 0.65))):
        dx, dy = (xx - cx) / 150, (yy - 400) / 150
        inside = dx**2 + dy**2 < 1
        dz = np.sqrt(np.clip(1 - dx**2 - dy**2, 0, 1))
        shade = np.clip(dx * light[0] + dy * light[1] + dz * light[2], 0, 1)
        grey[inside] = 30 + 200 * shade[inside]
    return grey


# --------------------------------------------------------------- colours --
def test_colours_follow_the_colour_wheel():
    for direction, hue in (("right", 0.0), ("up", 0.25), ("left", 0.5), ("down", 0.75)):
        result = analyze_luminance_gradient(save(ramp(direction)))
        found, brightness = colour_at(result, 0.5, 0.5)
        assert hue_distance(found, hue) < 0.03, (direction, found)
        assert brightness > 0.5, direction              # an even slope shows brightly


def test_ball_lit_from_another_side_stands_out():
    result = analyze_luminance_gradient(save(spheres(), "JPEG"))
    # Centres of the three balls (0-1 of the photo).
    left_lit = [colour_at(result, cx / W, 0.5)[0] for cx in (250, 600)]
    pasted = colour_at(result, 950 / W, 0.5)[0]
    # Lit from the upper left: brightness rises left and a little up (~0.44).
    for hue in left_lit:
        assert hue_distance(hue, 0.44) < 0.08, hue
    # Lit from the upper right: rises right and a little up (~0.06).
    assert hue_distance(pasted, 0.06) < 0.08, pasted
    assert hue_distance(pasted, left_lit[0]) > 0.3


# ------------------------------------------------------------ flat areas --
def test_flat_background_stays_dark():
    result = analyze_luminance_gradient(save(spheres()))
    _, brightness = colour_at(result, 0.05, 0.1)          # empty corner
    assert brightness < 0.15


def test_almost_flat_picture_says_so():
    flat = np.full((H, W), 128.0)
    result = analyze_luminance_gradient(save(flat))
    assert result.applicable
    assert result.full_strength < 1
    assert "almost flat" in result.findings[0].detail


# ------------------------------------------------------------- orientation --
def test_picture_follows_the_rotate_flag():
    """Stored sideways with "rotate 90" (orientation 6). Upright, the photo
    brightens to the RIGHT, so the picture must be red - not the colour of
    the stored, sideways direction."""
    stored = np.rot90(ramp("right"), k=1).copy()          # stored turned left
    exif = Image.Exif()
    exif[0x0112] = 6                                       # "turn right to view"
    result = analyze_luminance_gradient(save(stored, "JPEG", exif=exif))
    assert (result.analysed_width, result.analysed_height) == (W, H)
    hue, _ = colour_at(result, 0.5, 0.5)
    assert hue_distance(hue, 0.0) < 0.03


# ------------------------------------------------------------ sizes --
def test_big_photo_is_shrunk():
    big = np.asarray(Image.fromarray(spheres().astype(np.uint8)).resize((4000, 2667)), dtype=np.float64)
    result = analyze_luminance_gradient(save(big, "JPEG"))
    assert result.downscaled
    assert result.analysed_width == 1600
    assert max(picture(result).shape[:2]) <= 640


def test_tiny_and_broken_files():
    tiny = analyze_luminance_gradient(save(np.full((20, 20), 100.0)))
    assert not tiny.applicable and tiny.findings == [] and tiny.image is None
    broken = analyze_luminance_gradient(b"\xff\xd8\xff\xe0 not really a jpeg")
    assert not broken.applicable and broken.findings == []


# ---------------------------------------------------------------- scoring --
def test_view_never_changes_the_score():
    result = analyze_luminance_gradient(save(spheres()))
    assert [f.title for f in result.findings] == [READY]
    assert all(f.severity == "info" for f in result.findings)
    score = score_findings(result.findings)
    assert score.verdict == Verdict.AUTHENTIC and score.risk_score == 0


# -------------------------------------------------------------------- API --
def test_api_returns_the_gradient_view(client):
    upload = {"file": ("balls.png", save(spheres()), "image/png")}
    response = client.post("/api/analyze", files=upload)
    assert response.status_code == 200
    gradient = response.json()["luminance_gradient"]
    assert gradient["applicable"] is True
    assert gradient["image"].startswith("data:image/webp;base64,")
    titles = [f["title"] for f in response.json()["findings"] if f["tool"] == "gradient"]
    assert titles == [READY]


def test_api_gradient_note_does_not_decide_the_verdict(client):
    upload = {"file": ("balls.png", save(spheres()), "image/png")}
    body = client.post("/api/analyze", files=upload).json()
    assert READY not in body["verdict_reasons"]
