"""
file_validation.py  -  the SECURITY GATE for every uploaded file.

WHAT IT DOES:
    Before ANY analysis runs, the upload must pass these checks:
        1. It is not too big            (size limit, read in chunks)
        2. It is not empty
        3. Its REAL type is an allowed image type (magic bytes, not the filename)
        4. Pillow can really open it as an image
        5. Its pixel count is not huge  (blocks "decompression bombs")
    If all pass, it returns a `FileInfo` (see schemas/analysis.py).
    If any fails, it raises an HTTP error with a clear message.

WHY IT MATTERS:
    NetraAI is a security tool, so uploads are untrusted by default.
    Attackers may upload a .exe renamed to .jpg, a 5 MB file that expands
    to 20 GB of memory, or a 5 GB file to crash a free server.
    Every other tool can trust the data only AFTER this gate.

HOW IT IS USED (in a route, later):
    data = await read_upload(file)                      # step 1
    info = validate_image(data, filename=file.filename) # steps 2-5
"""

import hashlib
import io
import os

import magic  # reads the first bytes of the file to find its REAL type
from fastapi import HTTPException, UploadFile
from PIL import Image

from app.core.config import get_settings
from app.core.heif import sniff_heif  # importing it also lets Pillow open HEIC
from app.schemas.analysis import FileInfo

# The only file types we accept. Detected from magic bytes, never from the
# file name.
ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/tiff",
    "image/bmp",
    "image/heic",       # iPhone photos (HEVC inside a HEIF container)
    "image/heif",       # the same container, other codecs or makers
}

# We read uploads in small pieces (64 KB) instead of all at once.
CHUNK_SIZE = 64 * 1024


def clean_filename(name: str | None) -> str:
    """Make the user's filename safe to store and show.

    - Keeps only the last part, so "../../etc/passwd" becomes "passwd"
      (stops path tricks). Handles both / and \\ slashes.
    - Removes control characters (like newlines) that could break logs.
    - Cuts it to 255 characters.
    """
    if not name:
        return "unnamed"
    name = name.replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    return name[:255] or "unnamed"


async def read_upload(upload: UploadFile) -> bytes:
    """STEP 1: read the uploaded file into memory, but STOP early if it is
    too big. Reading in chunks means a 5 GB upload is cut off after 25 MB
    instead of filling the server's memory first."""
    settings = get_settings()
    limit = settings.max_upload_bytes

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=413,  # 413 = "payload too large"
                detail=f"File is too large. Maximum size is {settings.max_upload_mb} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def validate_image(data: bytes, filename: str | None) -> FileInfo:
    """STEPS 2-5: check the file and return its basic info.
    Raises HTTPException (400 / 415) if the file is not acceptable."""
    settings = get_settings()

    # STEP 2: empty file
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    # STEP 3: real file type from the first bytes (NOT the filename).
    # A .exe renamed to photo.jpg is detected here as "application/x-dosexec".
    mime_type = magic.from_buffer(data, mime=True)
    if mime_type not in ALLOWED_MIME_TYPES:
        # HEIC, when this libmagic does not know it (see sniff_heif).
        mime_type = sniff_heif(data) or mime_type
    if mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=415,  # 415 = "unsupported media type"
            detail=f"Unsupported file type: {mime_type}. "
                   "Allowed: JPEG, PNG, WebP, GIF, TIFF, BMP, HEIC.",
        )

    # STEP 4: can Pillow really open it as an image?
    # `Image.open` is lazy: it reads only the header, so width/height are
    # known WITHOUT decoding all the pixels (important for step 5).
    try:
        with Image.open(io.BytesIO(data)) as img:
            width, height = img.size
            image_format = img.format

            # STEP 5: pixel limit, checked BEFORE the pixels are decoded.
            # A tiny file can claim to be 100,000 x 100,000 pixels and eat
            # all the memory when opened. We refuse it here.
            if width * height > settings.max_image_pixels:
                raise HTTPException(
                    status_code=400,
                    detail=f"Image is too large ({width}x{height} pixels). "
                           f"Maximum is {settings.max_image_pixels:,} pixels.",
                )

            # `verify()` checks the file is not broken/truncated.
            # (After verify() this image object must not be used again.)
            img.verify()
    except HTTPException:
        raise  # our own errors above: pass them on unchanged
    except Exception:
        # Pillow could not read it, so it is corrupted or not a real image.
        # We do not show Pillow's internal message to the user.
        raise HTTPException(
            status_code=400,
            detail="The file could not be read as a valid image.",
        )

    return FileInfo(
        filename=clean_filename(filename),
        size_bytes=len(data),
        mime_type=mime_type,
        format=image_format,
        width=width,
        height=height,
        # SHA-256 fingerprint of the exact bytes. Same file = same hash.
        sha256=hashlib.sha256(data).hexdigest(),
    )
