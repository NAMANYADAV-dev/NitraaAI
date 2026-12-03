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
    assert [f["title"] for f in body["findings"]] == ["No camera metadata found"]
    # No scoring engine yet, so these stay at their defaults:
    assert body["risk_score"] == 0
    assert body["verdict"] == "unchecked"  # no overall verdict yet, so no all-clear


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
