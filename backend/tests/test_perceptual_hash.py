"""
test_perceptual_hash.py  -  "looks the same" fingerprints
(services/forensics/perceptual_hash.py, shown with the digest).

WHAT IT CHECKS:
    1. Copies of one picture stay close: re-saved at low quality, shrunk,
       brightened, as PNG, rotated only by an EXIF tag.
    2. Different pictures are far apart; a crop moves pHash (documented).
    3. The maths: hex form, dHash / aHash on tiny hand-made pictures, the
       DCT matrix against the formula, distance and plain words.
    4. Unreadable data gives None; the digest and the API carry the hashes.
    Run with:   uv run pytest
"""

import io
import math
import re
from functools import lru_cache

import numpy as np
import pytest
from PIL import Image, ImageEnhance

from app.services.forensics import perceptual_hash as ph
from app.services.forensics.digest import analyze_digest
from app.services.forensics.perceptual_hash import distance, likeness, perceptual_hashes

H, W = 600, 800


@lru_cache
def scene(seed: int = 0) -> Image.Image:
    """A photo-like picture: soft shapes at several sizes plus grain."""
    rng = np.random.default_rng(seed)
    out = np.zeros((H, W, 3))
    for step, amount in ((100, 70), (25, 30), (5, 10)):
        small = rng.normal(0, 1, (H // step + 2, W // step + 2, 3))
        small = Image.fromarray(((small + 4) * 30).clip(0, 255).astype(np.uint8))
        big = np.asarray(small.resize((W + 2 * step, H + 2 * step), Image.Resampling.BICUBIC), float)
        out += (big[:H, :W] / 30 - 4) * amount
    out += rng.normal(0, 3, out.shape)
    return Image.fromarray((out + 120).clip(0, 255).astype(np.uint8))


def save(picture: Image.Image, fmt: str = "JPEG", **options) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, fmt, **options)
    return buffer.getvalue()



def original():
    return perceptual_hashes(save(scene(), quality=95))


# ---------------------------------------------------- 1. copies stay close --
@pytest.mark.parametrize("name, make", [
    ("quality 40", lambda p: save(p, quality=40)),
    ("shrunk to 300 px", lambda p: save(p.resize((300, 225)), quality=90)),
    ("brightened 15 %", lambda p: save(ImageEnhance.Brightness(p).enhance(1.15), quality=90)),
    ("more contrast", lambda p: save(ImageEnhance.Contrast(p).enhance(1.2), quality=90)),
    ("as PNG", lambda p: save(p, "PNG")),
    ("as WebP", lambda p: save(p, "WEBP", quality=80)),
])
def test_copies_of_the_same_picture_stay_close(name, make):
    copy = perceptual_hashes(make(scene()))
    assert distance(original().phash, copy.phash) <= ph.SAME_PICTURE, name
    assert distance(original().dhash, copy.dhash) <= 10, name
    assert likeness(distance(original().phash, copy.phash)) == "the same picture"


def test_exif_rotated_copy_matches_the_upright_one():
    # Stored sideways with an "turn 90 degrees" tag: shown upright, hashed upright.
    exif = Image.Exif()
    exif[0x0112] = 6                                      # Orientation: rotate 90 CW to view
    sideways = scene().transpose(Image.Transpose.ROTATE_90)
    copy = perceptual_hashes(save(sideways, quality=95, exif=exif))
    assert distance(original().phash, copy.phash) <= ph.SAME_PICTURE


# ------------------------------------------------ 2. other pictures are far --
def test_different_pictures_are_far_apart():
    for seed in (1, 2, 3, 4):
        other = perceptual_hashes(save(scene(seed), quality=95))
        assert distance(original().phash, other.phash) > ph.PROBABLY_SAME, seed


def test_mirrored_and_cropped_copies_move_away():
    mirrored = perceptual_hashes(save(scene().transpose(Image.Transpose.FLIP_LEFT_RIGHT), quality=95))
    assert distance(original().phash, mirrored.phash) > ph.PROBABLY_SAME
    cropped = perceptual_hashes(save(scene().crop((80, 60, 720, 540)), quality=95))   # 10 % off each side
    assert distance(original().phash, cropped.phash) > ph.SAME_PICTURE


# ----------------------------------------------------------- 3. the maths --
def test_hex_form():
    hashes = original()
    for value in (hashes.phash, hashes.dhash, hashes.ahash):
        assert re.fullmatch(r"[0-9a-f]{16}", value)


def test_hex_puts_the_first_bit_highest():
    bits = np.zeros(64, dtype=bool)
    bits[0] = True
    assert ph._hex(bits) == "8000000000000000"
    assert ph._hex(np.ones(64, dtype=bool)) == "f" * 16


def test_dhash_of_a_left_to_right_ramp_is_all_ones():
    ramp = Image.fromarray(np.tile(np.arange(0, 256, 2, dtype=np.uint8), (64, 1)))   # brighter to the right
    hashes = perceptual_hashes(save(ramp, "PNG"))
    assert hashes.dhash == "f" * 16
    flipped = perceptual_hashes(save(ramp.transpose(Image.Transpose.FLIP_LEFT_RIGHT), "PNG"))
    assert flipped.dhash == "0" * 16


def test_ahash_of_a_half_white_picture():
    half = np.zeros((64, 64), dtype=np.uint8)
    half[:32] = 255                                       # top half white
    assert perceptual_hashes(save(Image.fromarray(half), "PNG")).ahash == "ffffffff00000000"


def test_dct_matrix_follows_the_formula():
    k, n = 3, 7
    assert math.isclose(ph._DCT[k, n], 2 * math.cos(math.pi * k * (2 * n + 1) / (2 * 32)))
    # Rows are orthogonal: the DCT of a picture can be undone.
    gram = ph._DCT @ ph._DCT.T
    assert np.allclose(gram - np.diag(np.diag(gram)), 0, atol=1e-9)


def test_distance_and_words():
    assert distance("0000000000000000", "0000000000000000") == 0
    assert distance("0000000000000000", "ffffffffffffffff") == 64
    assert distance("f0f0f0f0f0f0f0f0", "f0f0f0f0f0f0f0f1") == 1
    assert likeness(0) == "the same picture"
    assert likeness(9) == "probably the same picture, edited a little"
    assert likeness(30).startswith("different pictures")


# --------------------------------------------------- 4. edges and wiring --
def test_unreadable_data_gives_none():
    assert perceptual_hashes(b"not an image") is None
    assert analyze_digest(b"not an image", "x.jpg", "image/jpeg").perceptual is None


def test_grey_transparent_and_animated_pictures_work():
    grey = scene().convert("L")
    rgba = scene().convert("RGBA")
    frames = [scene(1).convert("P"), scene(2).convert("P")]
    gif = io.BytesIO()
    frames[0].save(gif, "GIF", save_all=True, append_images=frames[1:])
    for data in (save(grey, "PNG"), save(rgba, "PNG"), gif.getvalue()):
        assert perceptual_hashes(data) is not None


def test_digest_carries_the_hashes():
    data = save(scene(), quality=95)
    assert analyze_digest(data, "photo.jpg", "image/jpeg").perceptual == original()


def test_whole_analysis(client):
    data = save(scene(), quality=95)
    response = client.post("/api/analyze", files={"file": ("photo.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    assert response.json()["digest"]["perceptual"]["phash"] == original().phash


def test_flat_picture_gives_the_same_phash_as_imagehash():
    # Every frequency but the first is 0: only the first bit is set. Without
    # the rounding fix, 1e-13 crumbs turned into random bits (31 wrong).
    for grey in (0, 95, 255):
        flat = Image.new("L", (640, 480), grey)
        assert perceptual_hashes(save(flat, "PNG")).phash == ("8000000000000000" if grey else "0000000000000000")
