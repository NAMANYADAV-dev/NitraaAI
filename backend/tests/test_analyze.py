"""
test_analyze.py  -  automatic tests for /health and POST /api/analyze.

WHAT IT DOES:
    Each function starting with `test_` is one check. pytest runs them all
    and reports which passed or failed:

        uv run pytest

    Run this after EVERY change. If something that used to work breaks,
    a test turns red and tells you straight away.

PATTERN:  send a request  ->  assert (state what must be true).
"""

from app.core import file_validation
from app.core.config import Settings


def post_file(client, name: str, data: bytes, mime: str = "image/png"):
    """Helper: upload `data` to /api/analyze as a form file."""
    return client.post("/api/analyze", files={"file": (name, data, mime)})


# ---------------------------------------------------------------- /health --
def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_security_headers_present(client):
    headers = client.get("/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["cache-control"] == "no-store"


def test_cors_allows_only_listed_origin(client):
    ask = {"Access-Control-Request-Method": "GET"}
    good = client.options("/health", headers={"Origin": "http://localhost:3000", **ask})
    assert good.headers.get("access-control-allow-origin") == "http://localhost:3000"

    bad = client.options("/health", headers={"Origin": "http://evil.com", **ask})
    assert "access-control-allow-origin" not in bad.headers


# --------------------------------------------------------- valid uploads --
def test_valid_png_is_accepted(client, png_bytes):
    response = post_file(client, "pic.png", png_bytes)
    assert response.status_code == 200
    body = response.json()
    assert body["file"]["mime_type"] == "image/png"
    assert body["file"]["format"] == "PNG"
    assert (body["file"]["width"], body["file"]["height"]) == (64, 48)
    assert len(body["file"]["sha256"]) == 64
    # The metadata tool ran. Our test PNG has no EXIF, so it reports that:
    assert body["metadata"]["has_exif"] is False
    assert "No camera metadata found" in [f["title"] for f in body["findings"]]
    # The scoring engine ran. Only "no EXIF" (one LOW finding) was found,
    # which is not enough to doubt the image: authentic, with a low score.
    assert body["verdict"] == "authentic"
    assert 0 < body["risk_score"] <= 24
    assert "not proof" in body["verdict_summary"]
    assert body["verdict_reasons"] == []


def test_metadata_is_returned(client):
    """A JPEG with camera EXIF: the camera and editing software come back
    both as facts (metadata) and as findings."""
    import io

    from PIL import Image

    exif = Image.Exif()
    exif[271] = "OPPO"                      # Make
    exif[272] = "CPH2387"                   # Model
    exif[305] = "Adobe Photoshop 25.0"      # Software
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24), "red").save(buffer, "JPEG", exif=exif)

    body = post_file(client, "photo.jpg", buffer.getvalue(), "image/jpeg").json()
    assert body["metadata"]["camera_make"] == "OPPO"
    assert body["metadata"]["camera_model"] == "CPH2387"
    titles = {f["title"]: f["severity"] for f in body["findings"]}
    assert titles["Taken with OPPO CPH2387"] == "info"
    assert titles["Saved by editing software: Adobe Photoshop 25.0"] == "medium"


def test_valid_jpeg_is_accepted(client, jpeg_bytes):
    response = post_file(client, "photo.jpg", jpeg_bytes, "image/jpeg")
    assert response.status_code == 200
    assert response.json()["file"]["mime_type"] == "image/jpeg"


def test_same_file_gives_same_hash(client, png_bytes):
    first = post_file(client, "a.png", png_bytes).json()["file"]["sha256"]
    second = post_file(client, "b.png", png_bytes).json()["file"]["sha256"]
    assert first == second  # hash depends on the bytes, not the filename


# ------------------------------------------------------------------ digest --
def test_digest_hashes_match_python(client, png_bytes):
    """The three hashes must equal Python's own calculation on the same bytes."""
    import hashlib

    digest = post_file(client, "pic.png", png_bytes).json()["digest"]
    assert digest["md5"] == hashlib.md5(png_bytes).hexdigest()
    assert digest["sha1"] == hashlib.sha1(png_bytes).hexdigest()
    assert digest["sha256"] == hashlib.sha256(png_bytes).hexdigest()
    assert digest["size_bytes"] == len(png_bytes)
    assert digest["extension_matches"] is True


def test_wrong_extension_is_flagged(client, jpeg_bytes):
    """A real JPEG uploaded with a .png name: accepted, but flagged."""
    body = post_file(client, "holiday.png", jpeg_bytes, "image/png").json()
    assert body["digest"]["extension"] == "png"
    assert body["digest"]["extension_matches"] is False
    titles = {f["title"]: f["severity"] for f in body["findings"]}
    assert titles["Name says .png, but the file is really image/jpeg"] == "medium"


# ------------------------------------------------------------ jpeg quality --
def _jpeg_at(quality: int) -> bytes:
    """A small JPEG saved at a known quality (with some detail to compress)."""
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.radial_gradient("L").convert("RGB").resize((64, 48)).save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def test_jpeg_quality_is_estimated(client):
    body = post_file(client, "photo.jpg", _jpeg_at(90), "image/jpeg").json()
    assert body["jpeg_quality"]["is_jpeg"] is True
    assert body["jpeg_quality"]["estimated_quality"] == 90
    assert body["jpeg_quality"]["standard_tables"] is True
    assert len(body["jpeg_quality"]["luminance_table"]) == 64
    titles = [f["title"] for f in body["findings"]]
    assert "Last saved at JPEG quality 90" in titles
    assert "Strongly compressed" not in titles


def test_low_jpeg_quality_is_flagged(client):
    body = post_file(client, "photo.jpg", _jpeg_at(40), "image/jpeg").json()
    titles = {f["title"]: f["severity"] for f in body["findings"]}
    assert titles["Strongly compressed"] == "low"


def test_jpeg_quality_skips_png(client, png_bytes):
    body = post_file(client, "pic.png", png_bytes).json()
    assert body["jpeg_quality"]["is_jpeg"] is False
    assert body["jpeg_quality"]["estimated_quality"] is None


# --------------------------------------------------------------------- ELA --
def _photo_jpeg(paste_patch: bool) -> bytes:
    """A 640x480 'photo' (gradient + mild noise) saved 3 times at quality 80
    so it settles. Optionally a fresh noisy patch is pasted at x 400-520,
    y 100-200 (centre x=0.719, y=0.312) before the final save."""
    import io

    import numpy as np
    from PIL import Image, ImageFilter

    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[0:480, 0:640]
    base = np.stack([xx / 640 * 200 + 30, yy / 480 * 180 + 40, (xx + yy) / 1120 * 150 + 60], axis=2)
    photo = Image.fromarray(np.clip(base + rng.normal(0, 6, base.shape), 0, 255).astype(np.uint8))
    photo = photo.filter(ImageFilter.GaussianBlur(1))

    def resave(img: Image.Image) -> tuple[Image.Image, bytes]:
        buffer = io.BytesIO()
        img.save(buffer, "JPEG", quality=80)
        buffer.seek(0)
        return Image.open(buffer).convert("RGB"), buffer.getvalue()

    for _ in range(3):
        photo, data = resave(photo)
    if paste_patch:
        patch = Image.fromarray(rng.integers(60, 200, (100, 120, 3), dtype=np.uint8)).filter(ImageFilter.GaussianBlur(1))
        photo.paste(patch, (400, 100))
        photo, data = resave(photo)
    return data


def test_ela_finds_pasted_area(client):
    body = post_file(client, "edited.jpg", _photo_jpeg(paste_patch=True), "image/jpeg").json()
    ela = body["ela"]
    assert ela["applicable"] is True
    assert ela["image"].startswith("data:image/webp;base64,")
    assert len(ela["hotspots"]) == 1
    # The marker must land on the pasted patch (within 5% of the image size).
    marker = next(f for f in body["findings"] if f["tool"] == "ela" and f["evidence"])["evidence"]["marker"]
    assert abs(marker["x"] - 0.719) < 0.05 and abs(marker["y"] - 0.312) < 0.05


def test_ela_quiet_on_unedited_photo(client):
    body = post_file(client, "clean.jpg", _photo_jpeg(paste_patch=False), "image/jpeg").json()
    assert body["ela"]["hotspots"] == []
    assert "No area stands out in error level analysis" in [f["title"] for f in body["findings"]]


# ----------------------------------------------------------------- strings --
def test_strings_clean_jpeg_has_no_junk(client, jpeg_bytes):
    """Only text blocks are read, so a plain JPEG gives no junk strings."""
    strings = post_file(client, "photo.jpg", jpeg_bytes, "image/jpeg").json()["strings"]
    assert strings["total_found"] == 0
    assert strings["bytes_after_end"] == 0


def _code_payload() -> bytes:
    """A harmless PHP-style command line for the test, glued together from
    pieces at run time.

    WHY PIECES: written out in one piece in this source file, it looks
    exactly like a PHP "web shell", and Windows Defender quarantines (deletes)
    the whole test file. Built at run time, the file contains no such text,
    but the test still sends the real-looking payload to our tool.
    """
    return "".join(["<", "?", "ph", "p ", "sys", "tem", "('id'); ", "?", ">"]).encode()


def test_strings_flags_code_hidden_after_image(client, jpeg_bytes):
    """A command added after the end of a real JPEG: the upload is still a
    valid image (passes the gate) but must be flagged loudly."""
    payload = _code_payload()
    body = post_file(client, "photo.jpg", jpeg_bytes + payload, "image/jpeg").json()
    assert body["strings"]["bytes_after_end"] == len(payload)
    assert body["strings"]["code_like"][0]["region"] == "after-end"
    titles = {f["title"]: f["severity"] for f in body["findings"]}
    assert titles["Code or commands hidden inside the image"] == "high"
    assert titles[f"{len(payload)} bytes hidden after the end of the image"] == "medium"


# ----------------------------------------------------------- hidden pixels --
def _png(img) -> bytes:
    import io

    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


def test_hidden_pixels_finds_hidden_text(client):
    """Text drawn in the colour channels, then the right half made fully
    transparent: invisible in a viewer, but the tool must find it."""
    import numpy as np
    from PIL import Image, ImageDraw

    canvas = Image.new("RGB", (200, 150), (240, 240, 240))
    ImageDraw.Draw(canvas).text((120, 60), "SECRET 1234", fill=(10, 10, 10))
    rgba = np.dstack([np.asarray(canvas), np.full((150, 200), 255, np.uint8)])
    rgba[:, 100:, 3] = 0  # right half invisible

    body = post_file(client, "logo.png", _png(Image.fromarray(rgba, "RGBA"))).json()
    hidden = body["hidden_pixels"]
    assert hidden["hidden_content"] is True
    assert hidden["revealed_image"].startswith("data:image/webp;base64,")
    finding = next(f for f in body["findings"] if f["tool"] == "hidden-pixels")
    assert finding["severity"] == "medium"
    assert finding["evidence"]["marker"]["x"] > 0.5  # the text is in the right half


def test_hidden_pixels_normal_logo_is_fine(client):
    """A normal transparent logo: invisible area filled with one colour."""
    from PIL import Image, ImageDraw

    logo = Image.new("RGBA", (200, 150), (0, 0, 0, 0))
    ImageDraw.Draw(logo).ellipse((50, 25, 150, 125), fill=(220, 30, 30, 255))
    hidden = post_file(client, "logo.png", _png(logo)).json()["hidden_pixels"]
    assert hidden["has_transparency"] is True
    assert hidden["hidden_content"] is False
    assert hidden["revealed_image"] is None


def test_hidden_pixels_skips_jpeg(client, jpeg_bytes):
    hidden = post_file(client, "photo.jpg", jpeg_bytes, "image/jpeg").json()["hidden_pixels"]
    assert hidden["has_transparency"] is False
    # ...but the hidden-pixel view is still made, so the user can see the answer.
    assert hidden["pixel_map"].startswith("data:image/webp;base64,")


def test_filename_is_cleaned(client, png_bytes):
    response = post_file(client, "../../etc/passwd.png", png_bytes)
    assert response.json()["file"]["filename"] == "passwd.png"


# ------------------------------------------------------ rejected uploads --
def test_fake_image_is_rejected(client):
    """A Windows .exe renamed to .jpg must be caught by the magic-byte check."""
    response = post_file(client, "evil.jpg", b"MZ\x90\x00" + b"\x00" * 100, "image/jpeg")
    assert response.status_code == 415


def test_empty_file_is_rejected(client):
    response = post_file(client, "empty.png", b"")
    assert response.status_code == 400


def test_corrupt_image_is_rejected(client):
    broken = b"\xff\xd8\xff\xe0" + b"junk" * 20  # starts like a JPEG, then garbage
    response = post_file(client, "broken.jpg", broken, "image/jpeg")
    assert response.status_code == 400


def test_missing_file_field(client):
    assert client.post("/api/analyze").status_code == 422


def test_get_method_not_allowed(client):
    assert client.get("/api/analyze").status_code == 405


# ------------------------------------------------------- limits (patched) --
def test_too_many_pixels_is_rejected(client, png_bytes, monkeypatch):
    """`monkeypatch` temporarily swaps the settings, so we can test the limit
    with a tiny image instead of building a huge one."""
    tiny_limit = Settings(max_image_pixels=100)  # our PNG has 64*48 = 3072 pixels
    monkeypatch.setattr(file_validation, "get_settings", lambda: tiny_limit)
    response = post_file(client, "big.png", png_bytes)
    assert response.status_code == 400
    assert "too large" in response.json()["detail"]


def test_too_big_file_is_rejected(client, monkeypatch):
    one_mb_limit = Settings(max_upload_mb=1)
    monkeypatch.setattr(file_validation, "get_settings", lambda: one_mb_limit)
    response = post_file(client, "huge.png", b"\x00" * (2 * 1024 * 1024))
    assert response.status_code == 413


# ------------------------------------------------ CORS details (fix #4) --
def test_cors_preflight_details(client):
    response = client.options("/api/analyze", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-max-age"] == "600"
    assert "PUT" not in response.headers["access-control-allow-methods"]
    assert "access-control-allow-credentials" not in response.headers


def test_cors_refuses_other_headers_and_evil_sites(client):
    sneaky = client.options("/api/analyze", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "x-something-else",
    })
    assert sneaky.status_code == 400
    evil = client.post("/api/analyze", files={"file": ("x.png", b"no", "image/png")}, headers={"Origin": "https://evil.vercel.app"})
    assert "access-control-allow-origin" not in evil.headers           # the browser hides the reply


# ------------------------------------------------- score engine breakdown --
SECTION_ORDER = ["file_metadata", "location", "provenance", "edits", "hidden_data", "steganography", "lookups"]


def test_score_breakdown_is_returned(client, png_bytes):
    body = post_file(client, "pic.png", png_bytes).json()
    breakdown = body["score_breakdown"]
    assert [s["id"] for s in breakdown["sections"]] == SECTION_ORDER
    # Every built tool ran on this PNG, so every section with tools is fully covered.
    assert breakdown["coverage"] == 1.0
    assert all(s["coverage"] == 1.0 for s in breakdown["sections"] if s["tools_total"])
    # "No camera metadata found" (LOW) is the only evidence: File & metadata.
    by_id = {s["id"]: s for s in breakdown["sections"]}
    assert "No camera metadata found" in by_id["file_metadata"]["reasons"]
    # The engine's score is the score shown (authentic, inside its band).
    assert breakdown["score"] == body["risk_score"]
    # A clean PNG, all tools ran, nothing disagrees: high confidence.
    assert breakdown["reliability"] == 1.0
    assert breakdown["confidence_level"] == "high"


def test_low_jpeg_quality_lowers_reliability_not_the_verdict(client):
    body = post_file(client, "photo.jpg", _jpeg_at(40), "image/jpeg").json()
    breakdown = body["score_breakdown"]
    assert breakdown["reliability"] <= 0.5
    assert any("JPEG quality 40" in note for note in breakdown["reliability_notes"])
    # Pulls confidence down (all tools ran, sections agree: cube root of 0.5).
    assert breakdown["confidence"] < 0.8


# ------------------------------------------------- stego engine 1 (Pixel) --
def test_pixel_engine_reads_a_hidden_message(client):
    import io

    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(5)
    pixels = rng.integers(40, 200, (120, 160, 3), dtype=np.uint8)
    message = b"The meeting moved to Friday evening, same place as before."
    bits = np.unpackbits(np.frombuffer(message, np.uint8))
    flat = pixels.reshape(-1)
    flat[: len(bits)] = (flat[: len(bits)] & 0xFE) | bits
    buffer = io.BytesIO()
    Image.fromarray(flat.reshape(pixels.shape)).save(buffer, "PNG")

    body = post_file(client, "secret.png", buffer.getvalue()).json()
    assert body["stego_pixel"]["applicable"] is True
    assert body["stego_pixel"]["hits"][0]["preview"].startswith("The meeting moved")
    titles = {f["title"]: f["severity"] for f in body["findings"]}
    assert titles["A hidden text message is in the lowest pixel bits"] == "medium"
    steg = {s["id"]: s for s in body["score_breakdown"]["sections"]}["steganography"]
    assert steg["tools_ran"] == [
        "stego", "stego-pixel", "stego-statistical", "stego-structure", "stego-frequency", "stego-payload",
        "stego-metadata",
    ]
    assert body["stego_payload"]["pieces"][0]["kind"] == "text"     # the message, described
    assert body["stego_frequency"]["applicable"] is False      # a PNG: JPEG numbers only
    assert body["stego_structure"]["file_type"] == "PNG"
    # The Statistical engine is a second opinion: INFO only.
    assert body["stego_stats"]["applicable"] is True
    assert {f["severity"] for f in body["findings"] if f["tool"] == "stego-statistical"} == {"info"}
    assert "A hidden text message is in the lowest pixel bits" in steg["reasons"]


def test_pixel_engine_skips_jpeg(client, jpeg_bytes):
    body = post_file(client, "photo.jpg", jpeg_bytes, "image/jpeg").json()
    assert body["stego_pixel"]["applicable"] is False
    assert not [f for f in body["findings"] if f["tool"] == "stego-pixel"]


# ---------------------------------------------- stego engine 6 (Metadata) --
def test_metadata_engine_finds_base64_in_png_text(client):
    import base64
    import io
    import os

    from PIL import Image, PngImagePlugin

    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", base64.b64encode(os.urandom(600)).decode())
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 120, 150)).save(buffer, "PNG", pnginfo=info)

    body = post_file(client, "note.png", buffer.getvalue()).json()
    meta = body["stego_metadata"]
    assert meta["fields_checked"] == 1 and meta["sources"] == ["PNG text"]
    assert meta["hits"][0]["issue"] == "base64 block"
    titles = {f["title"]: f["severity"] for f in body["findings"] if f["tool"] == "stego-metadata"}
    assert titles == {"Encoded data hidden in PNG text Comment": "medium"}
    steg = {s["id"]: s for s in body["score_breakdown"]["sections"]}["steganography"]
    assert "stego-metadata" in steg["tools_ran"]
    assert "Encoded data hidden in PNG text Comment" in steg["reasons"]


def test_metadata_engine_is_quiet_on_a_plain_jpeg(client, jpeg_bytes):
    body = post_file(client, "photo.jpg", jpeg_bytes, "image/jpeg").json()
    assert {f["severity"] for f in body["findings"] if f["tool"] == "stego-metadata"} == {"info"}


# --------------------------------------------- stego engine 3 (Structure) --
def test_structure_engine_finds_a_zip_appended_to_a_jpeg(client, jpeg_bytes):
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("plan.txt", "the plans are in the safe")
    body = post_file(client, "photo.jpg", jpeg_bytes + buffer.getvalue(), "image/jpeg").json()
    structure = body["stego_structure"]
    assert structure["carved"][0]["where"] == "after the end of the image"
    titles = {f["title"]: (f["tool"], f["severity"]) for f in body["findings"]}
    assert titles["A ZIP archive (or Office / JAR file) is hidden after the end of the image"] == ("stego-structure", "high")
    assert body["verdict"] == "malicious"


# --------------------------------------------- stego engine 4 (Frequency) --
def test_frequency_engine_runs_on_a_jpeg(client):
    import io

    import numpy as np
    from PIL import Image

    noisy = np.random.default_rng(3).normal(128, 20, (240, 320, 3)).clip(0, 255).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(noisy).save(buffer, "JPEG", quality=85)
    body = post_file(client, "photo.jpg", buffer.getvalue(), "image/jpeg").json()
    freq = body["stego_frequency"]
    assert freq["applicable"] is True and freq["jsteg_share"] == 0.0
    assert [f["severity"] for f in body["findings"] if f["tool"] == "stego-frequency"] == ["info"]
