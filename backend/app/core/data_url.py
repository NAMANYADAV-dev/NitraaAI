"""
data_url.py  -  the pictures our tools send to the browser, kept small.

WHY:
    Every analysis sends 6-8 pictures (ELA, noise, copy-move, JPEG ghosts,
    gradient, PCA, hidden pixels) inside the JSON answer. As 900 px PNGs they
    made each answer 3-5.5 MB, and the free Hugging Face server sends only
    about 40 KB/s, so the answer took 2-3 MINUTES to arrive (found 2026-12-16).
    WebP at quality 80, at most 640 px, is a fraction of that and looks the
    same on screen. These pictures are only VIEWS for people: every number
    and finding is worked out on the full image before this step.

    Every browser NetraAI supports shows WebP (Chrome, Edge, Firefox, Safari 14+).
"""

import base64
import io

from PIL import Image

MAP_MAX_SIDE = 640   # longest side of a picture sent to the browser
MAP_QUALITY = 80     # WebP quality (0-100)


def webp_data_url(picture: Image.Image, *, max_side: int = MAP_MAX_SIDE,
                  resample: Image.Resampling = Image.Resampling.BICUBIC) -> str:
    """`picture` as "data:image/webp;base64,...", shrunk to `max_side`."""
    if picture.mode not in ("RGB", "RGBA", "L"):
        picture = picture.convert("RGBA" if "A" in picture.getbands() else "RGB")
    if max(picture.size) > max_side:
        picture = picture.copy()
        picture.thumbnail((max_side, max_side), resample)
    buffer = io.BytesIO()
    picture.save(buffer, "WEBP", quality=MAP_QUALITY, method=4)
    return "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
