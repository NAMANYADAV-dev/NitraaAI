"""
heif.py  -  HEIC/HEIF support in one place (the iPhone's default format).

WHAT IT DOES:
    1. Importing this module teaches Pillow to OPEN HEIC/HEIF files
       (pi-heif's register_heif_opener), so every tool that uses Pillow
       works on them. pi-heif only decodes; it never writes HEIC.
    2. `sniff_heif(data)` says whether bytes are HEIC/HEIF, from the
       file's ftyp box. Older libmagic builds (like the Windows one) do
       not know HEIC and answer "application/octet-stream".
    3. `heif_exif(data)` gives the EXIF block of a HEIC as a plain TIFF
       block, which exifread reads reliably (its own HEIC reader misses
       the EXIF of some files).
    4. `browser_preview(data, mime)` gives a JPEG copy of HEIC (and TIFF)
       for the website, because most browsers cannot show those types.

    It has no imports from the rest of the app, so anything may import it
    without import loops.
"""

import base64
import io

from PIL import Image
from pi_heif import register_heif_opener

register_heif_opener()

# The ftyp box's "brands". HEIC = HEVC-coded HEIF (iPhone). AVIF also uses
# this container, but is not accepted here.
HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs"}
HEIF_BRANDS = {b"mif1", b"msf1", b"heif"}
AVIF_BRANDS = {b"avif", b"avis"}


def sniff_heif(data: bytes) -> str | None:
    """"image/heic" / "image/heif" from the file's ftyp box, or None.
    Bytes 4-8 "ftyp", 8-12 major brand, 16.. compatible brands (4 each)."""
    if len(data) < 16 or data[4:8] != b"ftyp":
        return None
    size = int.from_bytes(data[0:4], "big")
    if not 16 <= size <= 256 or size > len(data):
        return None
    brands = {data[8:12]} | {data[i:i + 4] for i in range(16, size - 3, 4)}
    if brands & AVIF_BRANDS:
        return None
    if brands & HEIC_BRANDS:
        return "image/heic"
    if brands & HEIF_BRANDS:
        return "image/heif"
    return None


def heif_exif(data: bytes) -> bytes | None:
    """The EXIF of a HEIC/HEIF as TIFF bytes ("II*" / "MM*" ...), or None.
    Only reads the header and metadata boxes, never the pixels."""
    if not sniff_heif(data):
        return None
    try:
        with Image.open(io.BytesIO(data)) as img:
            exif = img.info.get("exif")
    except Exception:
        return None
    if not isinstance(exif, bytes):
        return None
    if exif.startswith(b"Exif\x00\x00"):
        exif = exif[6:]
    return exif if exif[:4] in (b"II*\x00", b"MM\x00*") else None


# ------------------------------------------------- preview for the browser --
# Browsers show JPEG, PNG, WebP, GIF and BMP. HEIC shows only in Safari and
# TIFF only in Safari too, so for these the server sends a JPEG copy.
NEEDS_PREVIEW = {"image/heic", "image/heif", "image/tiff"}
PREVIEW_MAX_SIDE = 2048      # big enough to look sharp, small enough to send
PREVIEW_QUALITY = 85


def browser_preview(data: bytes, mime_type: str) -> str | None:
    """A JPEG copy as "data:image/jpeg;base64,..." for types browsers cannot
    show, else None (the browser shows the original file itself).
    Same picture the tools analysed (no extra rotation), only smaller, so
    markers (placed as fractions of the width/height) still line up.
    Never raises: on any problem the website falls back to the original."""
    if mime_type not in NEEDS_PREVIEW:
        return None
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.seek(0)                                  # first page / frame
            img.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
            if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
                rgba = img.convert("RGBA")
                picture = Image.new("RGB", rgba.size, (255, 255, 255))
                picture.paste(rgba, mask=rgba.getchannel("A"))
            else:
                picture = img.convert("RGB")
        buffer = io.BytesIO()
        # Nothing but the pixels: no EXIF, GPS or ICC is copied into it.
        picture.save(buffer, format="JPEG", quality=PREVIEW_QUALITY)
    except Exception:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
