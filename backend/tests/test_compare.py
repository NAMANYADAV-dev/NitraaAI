"""
Tests for services/forensics/compare.py and POST /api/compare.

The pictures are made here: a busy photo-like picture (so the fingerprints
have detail to work with), copies saved again, resized, cropped and edited.
"""

import io

import numpy as np
import pytest
from PIL import Image

from app.services.forensics import compare as compare_module
from app.services.forensics.compare import compare_images


def photo(size=(640, 480), seed=1) -> Image.Image:
    """A photo-like picture: smooth shapes plus grain."""
    rng = np.random.default_rng(seed)
    h, w = size[1], size[0]
    y, x = np.mgrid[0:h, 0:w] / max(h, w)
    base = np.stack([
        128 + 90 * np.sin(6 * x + seed), 128 + 80 * np.cos(5 * y + 2 * x), 128 + 70 * np.sin(4 * (x + y) + seed * 2),
    ], axis=2)
    base += rng.normal(0, 6, base.shape)
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")


def save(picture: Image.Image, fmt="JPEG", quality=92) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, fmt, **({"quality": quality} if fmt == "JPEG" else {}))
    return buffer.getvalue()


def run(a: bytes, b: bytes):
    import hashlib
    return compare_images(a, b, hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest(), "JPEG", "JPEG")


def edited(picture: Image.Image, box=(400, 100, 520, 200), colour=(250, 30, 30)) -> Image.Image:
    copy = picture.copy()
    copy.paste(colour, box)
    return copy


# ---------- relation ----------

def test_identical_files():
    data = save(photo())
    result = run(data, data)
    assert result.identical_files and result.relation == "identical"
    assert result.phash_distance == 0
    assert result.changed_share == 0 and result.areas == []
    assert result.summary == "The two files are byte for byte the same."


def test_saved_again_is_the_same_picture_with_no_changed_area():
    picture = photo()
    result = run(save(picture, quality=95), save(picture, quality=70))
    assert not result.identical_files
    assert result.relation == "same" and result.phash_distance <= 5
    assert result.areas == [] and result.changed_share < 0.01
    assert "no area changed beyond saving noise" in result.summary


def test_resized_copy_is_still_compared():
    picture = photo()
    result = run(save(picture), save(picture.resize((320, 240))))
    assert result.relation == "same" and result.same_shape
    assert result.areas == []


def test_edit_is_found_and_boxed():
    picture = photo()
    result = run(save(picture), save(edited(picture)))
    assert result.relation in ("same", "similar")
    assert len(result.areas) == 1
    area = result.areas[0]
    # The pasted box was x 400-520, y 100-200 of 640x480 (block grid: within one block).
    assert area.x == pytest.approx(400 / 640, abs=16 / 640)
    assert area.y == pytest.approx(100 / 480, abs=16 / 480)
    assert area.w == pytest.approx(120 / 640, abs=32 / 640)
    assert area.h == pytest.approx(100 / 480, abs=32 / 480)
    assert 0.02 < result.changed_share < 0.08
    assert "1 area changed" in result.summary
    assert result.difference_image.startswith("data:image/png;base64,")
    assert result.second_image.startswith("data:image/jpeg;base64,")


def test_two_edits_give_two_areas_biggest_first():
    picture = edited(edited(photo()), box=(40, 300, 100, 340), colour=(20, 220, 20))
    result = run(save(photo()), save(picture))
    assert len(result.areas) == 2
    assert result.areas[0].w * result.areas[0].h > result.areas[1].w * result.areas[1].h


def test_different_pictures():
    result = run(save(photo(seed=1)), save(photo(seed=7).transpose(Image.Transpose.FLIP_TOP_BOTTOM)))
    assert result.relation == "different" and result.phash_distance > 12
    assert result.summary.startswith("Different pictures")


def test_crop_is_not_compared_pixel_by_pixel():
    picture = photo()
    result = run(save(picture), save(picture.crop((0, 0, 480, 480))))
    assert not result.same_shape
    assert result.changed_share is None and result.difference_image is None and result.areas == []
    assert result.second_image is not None          # still shown, to look at


def test_png_and_jpeg_of_the_same_picture():
    picture = photo()
    import hashlib
    a, b = save(picture, "PNG"), save(picture, "JPEG", 90)
    result = compare_images(a, b, hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest(), "PNG", "JPEG")
    assert result.relation == "same"
    assert result.first.format == "PNG" and result.second.format == "JPEG"
    assert result.first.jpeg_quality is None and result.second.jpeg_quality == 90


def test_facts_side_by_side():
    picture = photo()
    a, b = save(picture), save(picture.resize((320, 240)), quality=60)
    result = run(a, b)
    assert (result.first.width, result.first.height) == (640, 480)
    assert (result.second.width, result.second.height) == (320, 240)
    assert result.first.size_bytes == len(a) and result.second.size_bytes == len(b)
    assert result.second.jpeg_quality == 60


def test_big_picture_is_compared_at_work_size():
    picture = photo((2400, 1200))
    result = run(save(picture), save(edited(picture, box=(1600, 200, 2000, 500))))
    assert (result.work_width, result.work_height) == (compare_module.WORK_SIDE, 512)
    assert len(result.areas) == 1


def test_unreadable_picture_compares_files_only():
    result = compare_images(b"not a picture", b"also not", "a" * 64, "b" * 64)
    assert result.relation == "unknown" and result.phash_distance is None
    assert result.difference_image is None


# ---------- the route ----------

def test_route(client):
    picture = photo()
    response = client.post("/api/compare", files={
        "first": ("a.jpg", save(picture), "image/jpeg"),
        "second": ("b.jpg", save(edited(picture)), "image/jpeg"),
    })
    assert response.status_code == 200
    body = response.json()
    assert body["relation"] in ("same", "similar") and len(body["areas"]) == 1


def test_route_needs_both_files(client):
    response = client.post("/api/compare", files={"first": ("a.jpg", save(photo()), "image/jpeg")})
    assert response.status_code == 422


def test_route_checks_the_second_file_too(client):
    response = client.post("/api/compare", files={
        "first": ("a.jpg", save(photo()), "image/jpeg"),
        "second": ("b.jpg", b"MZ this is not an image", "image/jpeg"),
    })
    assert response.status_code in (400, 415)


def test_small_pictures_get_a_caution():
    picture = photo((300, 200))
    result = run(save(picture), save(edited(picture, box=(150, 60, 250, 140))))
    assert result.areas and "saving noise can look like a change" in result.note


def test_bold_edit_with_far_fingerprints_is_still_the_same_picture():
    picture = photo()
    result = run(save(picture), save(edited(picture)))
    if result.phash_distance > 12:                      # the fingerprints moved far
        assert result.relation == "similar"
        assert result.summary.startswith("The same picture with parts changed")
    assert result.note == ""                            # 640 px: no caution
