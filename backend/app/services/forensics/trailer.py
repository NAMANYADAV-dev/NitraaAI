"""
trailer.py  -  Metadata upgrade: recognise normal phone data after the image.

WHAT IT DOES:
    `read_trailer(trailer)` gets the bytes that come AFTER the image's end
    marker (the "trailer") and tries to split them, from start to finish,
    into pieces phones are known to write there:

        Embedded JPEG    a second picture: depth map, HDR "gain map"
                         (Pixel Ultra HDR, iPhone), or a preview. Starts
                         FF D8 and ends FF D9.
        Motion video     an MP4 clip (Google Motion Photo, Samsung Motion
                         Photo). Made of "boxes": [size 4][type 4][data].
        Samsung SEF      Samsung's own block, always at the very end:
                         ... "SEFH" directory ... [length 4] "SEFT".
        Phone JSON       a small JSON text block naming the device, as
                         OPPO / OnePlus / realme camera apps write.
        Padding          only 00 or FF bytes.

    If EVERY byte belongs to a known piece, the trailer is "recognised" and
    the strings tool can call it normal phone data instead of raising the
    "bytes hidden after the end of the image" alarm. Any leftover bytes stay
    "unknown", and the alarm stays.

WHY IT MATTERS FOR FORENSICS:
    - Without this, nearly every modern phone photo gets a false alarm,
      which teaches people to ignore the alarm when it really matters.
    - The pieces also tell us something: a motion video or a Samsung block
      fits the camera named in EXIF; a Samsung block in a photo that claims
      to be from an iPhone does not.

SAFETY (an attacker can fake a trailer too):
    - Each piece is checked by its STRUCTURE, not by a keyword: the JPEG
      must walk to its own end marker, MP4 boxes must chain exactly to the
      end, the Samsung block's length must point at "SEFH", the JSON must
      parse. A fake that only copies a keyword is left "unknown".
    - Recognising a trailer never hides code: the strings tool still scans
      these bytes, and code found there is still a HIGH finding.
    - Limits on piece count and nesting stop a crafted file from making us
      loop forever.
"""

import json
import struct

from pydantic import BaseModel, Field

MAX_PIECES = 16            # more pieces than this is not a normal phone photo
MAX_JSON_BYTES = 64 * 1024 # phone JSON blocks are small
MP4_BOX_TYPES_START = (b"ftyp",)  # a real MP4 starts with its "ftyp" box

# JSON keys that name the phone. Only one needs to be present.
DEVICE_KEYS = ("device", "model", "brand", "manufacturer", "make")


class TrailerPiece(BaseModel):
    """One recognised part of the trailer."""

    kind: str     # "jpeg", "mp4", "samsung-sef", "json", "padding"
    label: str    # readable, e.g. "Embedded JPEG (depth map or HDR gain map)"
    offset: int   # position inside the trailer, in bytes
    size: int


class TrailerResult(BaseModel):
    """What the bytes after the image are."""

    size: int = 0                       # total bytes after the end marker
    pieces: list[TrailerPiece] = Field(default_factory=list)
    unknown_bytes: int = 0              # bytes that fit no known piece
    recognised: bool = False            # True = every byte is known phone data
    device_hint: str | None = None      # "Samsung", "Google", "OPPO family" ... when a piece says so


# ---------------------------------------------------------------------------
# One reader per kind of piece. Each gets the trailer and a start position,
# and returns the piece's size if it really is that kind, else None.
# ---------------------------------------------------------------------------
def _jpeg_size(data: bytes, start: int) -> int | None:
    """A complete JPEG starting at `start`: walk its blocks to FF D9."""
    size = len(data)
    if data[start : start + 3] != b"\xff\xd8\xff":
        return None
    pos = start + 2
    while pos + 4 <= size:
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xD9:
            return pos + 2 - start
        if marker == 0xFF or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            pos += 1 if marker == 0xFF else 2
            continue
        length = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
        if length < 2:
            return None
        pos += 2 + length
        if marker == 0xDA:  # compressed data: skip to the next real marker
            while pos + 1 < size:
                if data[pos] == 0xFF and data[pos + 1] != 0x00 and not 0xD0 <= data[pos + 1] <= 0xD7:
                    break
                pos += 1
    if pos + 2 <= size and data[pos : pos + 2] == b"\xff\xd9":
        return pos + 2 - start
    return None


def _mp4_size(data: bytes, start: int) -> int | None:
    """An MP4 starting at `start`: boxes that chain exactly to the end of
    the trailer, the first one being "ftyp". Every box type must be 4
    printable letters, so random bytes do not pass."""
    if data[start + 4 : start + 8] not in MP4_BOX_TYPES_START:
        return None
    pos, size, boxes = start, len(data), 0
    while pos < size:
        if pos + 8 > size or boxes > 10_000:
            return None
        box_size, box_type = struct.unpack(">I4s", data[pos : pos + 8])
        if not all(0x20 <= b <= 0x7E for b in box_type):
            return None
        if box_size == 1:  # 64-bit size follows
            if pos + 16 > size:
                return None
            box_size = struct.unpack(">Q", data[pos + 8 : pos + 16])[0]
        elif box_size == 0:  # "runs to the end of the file"
            box_size = size - pos
        if box_size < 8 or pos + box_size > size:
            return None
        pos += box_size
        boxes += 1
    return pos - start


def _samsung_sef_start(data: bytes) -> int | None:
    """Samsung's block sits at the very end: ...SEFH...[length]SEFT.
    The 4-byte length (little-endian) says how far back "SEFH" is.
    Returns where the block starts, or None."""
    if len(data) < 12 or data[-4:] != b"SEFT":
        return None
    directory = struct.unpack("<I", data[-8:-4])[0]
    header = len(data) - 8 - directory
    if header < 0 or data[header : header + 4] != b"SEFH":
        return None
    # The directory lists the data blocks and how far before the header
    # each one starts; the earliest one is where Samsung's data begins.
    try:
        count = struct.unpack("<I", data[header + 8 : header + 12])[0]
        earliest = header
        for i in range(min(count, 1000)):
            entry = header + 12 + i * 12
            offset_back = struct.unpack("<I", data[entry + 4 : entry + 8])[0]
            earliest = min(earliest, header - offset_back)
        return earliest if earliest >= 0 else None
    except struct.error:
        return header


def _json_size(data: bytes, start: int) -> tuple[int, str | None] | None:
    """A JSON object starting at `start` that names a device. Returns
    (size, device name) or None. Parsed for real, so a "{" plus junk fails."""
    if data[start : start + 1] != b"{":
        return None
    end = data.find(b"}", start)
    # Try each closing brace in turn (JSON can contain nested objects).
    while end != -1 and end - start < MAX_JSON_BYTES:
        try:
            value = json.loads(data[start : end + 1].decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            end = data.find(b"}", end + 1)
            continue
        if not isinstance(value, dict):
            return None
        device = next((str(v) for k, v in value.items() if k.lower() in DEVICE_KEYS and v), None)
        return (end + 1 - start, device[:60]) if device else None
    return None


def _padding_size(data: bytes, start: int) -> int | None:
    """Only 00 or only FF bytes from `start` to the end."""
    rest = data[start:]
    if rest and (rest.count(0) == len(rest) or rest.count(0xFF) == len(rest)):
        return len(rest)
    return None


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------
def read_trailer(trailer: bytes) -> TrailerResult:
    """Split the bytes after the image into known phone pieces."""
    result = TrailerResult(size=len(trailer))
    if not trailer:
        return result

    # Samsung's block is read from the END, so cut it off first; the
    # pieces before it (often a motion video) are read from the start.
    body_end = len(trailer)
    try:
        sef = _samsung_sef_start(trailer)
    except (struct.error, IndexError):
        sef = None
    if sef is not None:
        body_end = sef
        result.device_hint = "Samsung"

    body = trailer[:body_end]
    pos = 0
    try:
        while pos < len(body) and len(result.pieces) < MAX_PIECES:
            if (size := _jpeg_size(body, pos)) is not None:
                result.pieces.append(TrailerPiece(
                    kind="jpeg", label="Embedded JPEG (depth map, HDR gain map or preview)", offset=pos, size=size))
            elif (size := _mp4_size(body, pos)) is not None:
                result.pieces.append(TrailerPiece(
                    kind="mp4", label="Motion photo video (MP4)", offset=pos, size=size))
                result.device_hint = result.device_hint or "Google or Samsung (motion photo)"
            elif (found := _json_size(body, pos)) is not None:
                size, device = found
                result.pieces.append(TrailerPiece(
                    kind="json", label=f"Camera app data naming the device: {device}", offset=pos, size=size))
                result.device_hint = result.device_hint or device
            elif (size := _padding_size(body, pos)) is not None:
                result.pieces.append(TrailerPiece(kind="padding", label="Empty padding", offset=pos, size=size))
            else:
                break  # these bytes fit nothing we know
            pos += size
    except (struct.error, IndexError, ValueError):
        pass  # a broken piece: what is left stays unknown

    if sef is not None:
        result.pieces.append(TrailerPiece(
            kind="samsung-sef", label="Samsung camera data (SEF block)", offset=sef, size=len(trailer) - sef))

    known = sum(piece.size for piece in result.pieces)
    result.unknown_bytes = max(0, len(trailer) - known)
    result.recognised = result.unknown_bytes == 0
    return result
