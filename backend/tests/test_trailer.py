"""
test_trailer.py  -  tests for the phone trailer reader (trailer.py) and how
the strings tool uses it.

WHAT IT CHECKS:
    1. Each kind of normal phone data after the image is recognised:
       embedded JPEG, motion-photo MP4, Samsung SEF block, phone JSON,
       padding, and mixes of them (Pixel: gain map + video; Samsung:
       video + SEF block).
    2. Fakes are NOT recognised: a copied "SEFT" ending, "ftyp" followed by
       junk, JSON with no device, a cut-off JPEG, random bytes. Leftover
       bytes after a real piece are counted as unknown.
    3. The strings tool:
         - known phone data  -> INFO "Normal phone data ..." (no alarm)
         - leftover bytes    -> MEDIUM, counting only the unknown bytes
         - code in "phone data" -> HIGH code finding + MEDIUM for all bytes

    NOTE: Windows Defender deletes files that contain web-shell text, so the
    code sample is put together from pieces at run time.
    Run with:   uv run pytest
"""

import io
import struct

from PIL import Image

from app.schemas.finding import Severity
from app.services.forensics.strings import analyze_strings
from app.services.forensics.trailer import read_trailer

NORMAL = "Normal phone data after the end of the image"
CODE = "Code or commands hidden inside the image"


# ------------------------------------------------------------------ helpers --
def jpeg(size=(16, 16)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "teal").save(buffer, "JPEG")
    return buffer.getvalue()


def box(kind: bytes, payload: bytes = b"") -> bytes:
    """One MP4 box: [size 4][type 4][data]."""
    return struct.pack(">I", 8 + len(payload)) + kind + payload


MP4 = box(b"ftyp", b"isom\x00\x00\x02\x00") + box(b"moov", b"\x00" * 16) + box(b"mdat", b"\x01" * 64)


def samsung_sef(data: bytes = b"MotionPhoto_Data" + b"\x00" * 24) -> bytes:
    """A Samsung block: data, then the SEFH directory (one entry pointing
    back to the data), then [directory length] "SEFT"."""
    entry = struct.pack("<HHII", 0, 0x0A30, len(data), len(data))
    directory = b"SEFH" + struct.pack("<II", 107, 1) + entry
    return data + directory + struct.pack("<I", len(directory)) + b"SEFT"


def kinds(trailer: bytes) -> list[str]:
    return [piece.kind for piece in read_trailer(trailer).pieces]


def strings_findings(after_end: bytes) -> dict[str, Severity]:
    result = analyze_strings(jpeg((64, 48)) + after_end, "image/jpeg")
    return {finding.title: finding.severity for finding in result.findings}


# ------------------------------------------------- recognised phone data --
def test_each_known_piece_is_recognised():
    cases = {
        "jpeg": jpeg(),
        "mp4": MP4,
        "samsung-sef": samsung_sef(),
        "json": b'{"Device":"OPPO CPH2387","watermark":true}',
        "padding": b"\x00" * 64,
    }
    for kind, trailer in cases.items():
        result = read_trailer(trailer)
        assert result.recognised, kind
        assert result.unknown_bytes == 0
        assert [p.kind for p in result.pieces] == [kind]


def test_pixel_style_gain_map_plus_motion_video():
    trailer = jpeg() + MP4
    result = read_trailer(trailer)
    assert result.recognised
    assert kinds(trailer) == ["jpeg", "mp4"]
    assert sum(p.size for p in result.pieces) == len(trailer)


def test_samsung_motion_photo():
    result = read_trailer(MP4 + samsung_sef())
    assert result.recognised
    assert [p.kind for p in result.pieces] == ["mp4", "samsung-sef"]
    assert result.device_hint == "Samsung"


def test_device_hint_from_json():
    result = read_trailer(b'{"brand": "realme", "lens": "main"}')
    assert result.device_hint == "realme"


def test_empty_trailer():
    result = read_trailer(b"")
    assert result.size == 0 and result.pieces == [] and result.recognised is False


# ----------------------------------------------------- fakes are rejected --
def test_fakes_are_not_recognised():
    fakes = {
        "copied SEFT ending": b"secret data here" + struct.pack("<I", 5) + b"SEFT",
        "ftyp then junk": b"\x00\x00\x00\x10ftypisom" + b"z" * 20,
        "mp4 box with bad type": box(b"ftyp", b"isom") + box(b"\x01\x02\x03\x04", b"xx"),
        "json without a device": b'{"x": 1, "y": 2}',
        "not json at all": b"{ this is not json }",
        "cut-off jpeg": jpeg()[:40],
        "random bytes": bytes(range(256)),
    }
    for name, trailer in fakes.items():
        result = read_trailer(trailer)
        assert not result.recognised, name
        assert result.unknown_bytes == len(trailer), name


def test_leftover_after_a_real_piece_is_unknown():
    result = read_trailer(jpeg() + b"secret payload")
    assert not result.recognised
    assert [p.kind for p in result.pieces] == ["jpeg"]
    assert result.unknown_bytes == len(b"secret payload")


def test_many_pieces_stop_at_the_limit():
    # 100 tiny JPEGs: more than any phone writes. Must stop, not loop forever.
    result = read_trailer(jpeg((8, 8)) * 100)
    assert len(result.pieces) <= 16
    assert not result.recognised


# ---------------------------------------------------- the strings tool --
def test_no_alarm_for_phone_data():
    titles = strings_findings(jpeg() + MP4)
    assert titles[NORMAL] == Severity.INFO
    assert not any("hidden after the end" in title for title in titles)


def test_alarm_counts_only_unknown_bytes():
    titles = strings_findings(jpeg() + b"secret payload")
    assert titles[f"{len(b'secret payload')} bytes hidden after the end of the image"] == Severity.MEDIUM
    assert NORMAL not in titles


def test_code_inside_phone_data_still_raises_the_alarm():
    code = "<" + "?php " + "sys" + "tem($_GET['c']); ?>"   # built from pieces (Defender)
    trailer = ('{"Device":"' + code + '"}').encode()
    assert read_trailer(trailer).recognised  # it LOOKS like phone JSON ...
    titles = strings_findings(trailer)
    assert titles[CODE] == Severity.HIGH     # ... but the code is still found
    assert titles[f"{len(trailer)} bytes hidden after the end of the image"] == Severity.MEDIUM
    assert NORMAL not in titles


def test_strings_result_carries_the_trailer():
    result = analyze_strings(jpeg((64, 48)) + MP4, "image/jpeg")
    assert result.trailer is not None
    assert result.trailer.recognised
    assert analyze_strings(jpeg((64, 48)), "image/jpeg").trailer is None
