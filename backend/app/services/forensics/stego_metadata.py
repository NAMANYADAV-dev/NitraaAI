"""
stego_metadata.py  -  steganography engine 6 of 6 (Metadata): data hidden
INSIDE the metadata fields themselves.

WHAT IT DOES:
    Metadata fields are meant to hold short, readable values: a camera name,
    a date, a caption. A hiding tool can stuff anything into them, because
    viewers show only a few fields and never check what the rest hold. So
    this engine reads the FULL value of every text field in:

        EXIF          every text tag of the main, Exif, GPS and Interop
                      blocks (Pillow), plus unknown binary tags
        XMP           every property, as element text or attribute
                      (the packet is found by xmp.py, extended XMP included)
        IPTC          every dataset (captions, keywords, credits ...)
        JPEG comment  every COM block
        PNG text      tEXt, zTXt (compressed) and iTXt chunks

    and looks for five things:

        base64 block     100+ characters of A-Z a-z 0-9 + / that decode.
                         Base64 turns any bytes into letters, so it is how a
                         file or a secret is put in a text field.
        hex block        100+ characters of 0-9 a-f (the same trick, 2
                         characters per byte).
        random text      a long value with no spaces whose characters are
                         as mixed as encrypted data (Shannon entropy 5.5+
                         bits per character; English is about 4.2).
        text after NUL   characters after the zero byte that ends a text
                         value. Every reader stops at the zero, so whatever
                         follows is invisible - a classic hiding spot.
        oversize field   a value far longer than the field is ever used
                         for (e.g. an EXIF camera name of 5 KB).

    Every decoded block is named by the Payload engine's describe()
    (file type, program code, text, encrypted data ...).

NORMAL DATA IS NOT FLAGGED:
    Many apps store encoded data on purpose: Google keeps the portrait depth
    map and the original photo as base64 pictures in XMP (GDepth:Data,
    GImage:Data), Apple stores settings as binary plists, ImageMagick keeps
    copies of profiles as hex in PNG "Raw profile type ..." chunks, Windows
    pads EXIF with zeros. Pictures, plists, padding and these known fields
    are listed as INFO only. Short IDs and hashes (32-64 hex characters,
    88-character signatures) are below the 100-character line.

SEVERITY (no double counting):
    HIGH    a block that decodes to a FILE or PROGRAM CODE that nothing
            else found (payload_scan.py already scores base64 runs of 200+
            characters that decode to a file or script, and files sitting
            in metadata as they are - those are marked "already reported").
    MEDIUM  any other base64 / hex block, random text, text after NUL, an
            encrypted-looking binary EXIF tag.
    LOW     oversize field alone (big, but nothing encoded in it).
    INFO    nothing found, or only known normal encoded data.

SAFETY:
    Values are only read and measured. Decoding is capped (MAX_DECODE bytes
    per block), compressed PNG text is inflated with a size cap (no zip
    bomb), and at most MAX_FIELDS fields and MAX_HITS hits are kept.
"""

import base64
import binascii
import io
import math
import re
import struct
import zlib
from collections import Counter

from PIL import ExifTags, Image, IptcImagePlugin
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.payload_scan import MIN_BASE64 as SCAN_MIN_BASE64
from app.services.forensics.payload_scan import PICTURE_SIGNATURES, _file_kind
from app.services.forensics.stego_payload import PayloadPiece, describe
from app.services.forensics.xmp import _find_packets

TOOL = "stego-metadata"

MIN_BLOCK = 100                # characters: shorter runs are IDs, hashes, signatures
MIN_RANDOM_TEXT = 100          # characters for the "random text" check
RANDOM_ENTROPY = 5.5           # bits per character (English ~4.2, base64 ~6.0)
MAX_SPACE_SHARE = 0.02         # random text has (almost) no spaces
MIN_AFTER_NUL = 8              # characters after a zero byte that count
MAX_DECODE = 64 * 1024         # bytes decoded per block
MAX_TEXT = 1024 * 1024         # bytes inflated per compressed PNG text chunk
MAX_FIELDS = 3000
MAX_HITS = 20
MIN_BINARY_TAG = 256           # bytes: smaller unknown EXIF binary tags say nothing

# Longest normal value per place (bytes). Longer is "oversize".
OVERSIZE = {
    "EXIF": 1024,              # camera names, dates, descriptions
    "IPTC": 2000,              # the IPTC standard's own limit (caption)
    "JPEG comment": 4096,
    "XMP": 16 * 1024,
    "PNG text": 256 * 1024,    # AI generators write long JSON workflows
}

# Fields known to hold encoded data on purpose (lower case, matched as the
# start of the name). Their blocks are listed as INFO.
KNOWN_ENCODED = (
    "gimage:data", "gdepth:data", "gdepth:confidence",   # Google portrait / depth
    "xmpgimg:image",                                     # XMP thumbnail
    "raw profile type",                                  # ImageMagick profiles in PNG
    "xml:com.adobe.xmp",                                 # XMP in PNG (read as XMP)
    "icc:", "mpf:",
)
# Decoded data that is a normal embedded thing, not a hidden one.
NORMAL_DECODED = PICTURE_SIGNATURES + (b"bplist00",)     # pictures, Apple settings

# EXIF tags that are binary by design or pointers (read elsewhere or never text).
SKIP_EXIF_TAGS = {
    0x927C,   # MakerNote (maker_notes.py)
    0xC4A5,   # PrintIM
    0xC634,   # DNG private data
    0x8769, 0x8825, 0xA005,   # pointers to the Exif / GPS / Interop blocks
    0x0111, 0x0117, 0x0201, 0x0202,   # strip / thumbnail offsets and sizes
    0x02BC,   # XMP stored in a TIFF tag (read as XMP)
    0x83BB,   # IPTC stored in a TIFF tag (read as IPTC)
    0x8773,   # ICC profile
}
XP_TAGS = {0x9C9B, 0x9C9C, 0x9C9D, 0x9C9E, 0x9C9F}   # Windows title/comment/... in UTF-16
USER_COMMENT = 0x9286

_BASE64 = re.compile(r"[A-Za-z0-9+/_-]{%d,}={0,2}" % MIN_BLOCK)
_HEX = re.compile(r"[0-9A-Fa-f]{%d,}" % MIN_BLOCK)
_XMP_ELEMENT = re.compile(r"<([A-Za-z][\w.-]*:[\w.-]+)\b[^>]*>([^<]+)</\1>")
_XMP_ATTRIBUTE = re.compile(r"\s([A-Za-z][\w.-]*:[\w.-]+)=\"([^\"]*)\"")
_XML_LINE_BREAK = re.compile(r"&#x[aAdD];|&#1[03];|\r|\n")


class MetadataHit(BaseModel):
    """One suspicious (or known normal) value in a metadata field."""

    source: str                  # "EXIF", "XMP", "IPTC", "JPEG comment", "PNG text"
    field: str                   # "UserComment", "dc:description", "Comment" ...
    issue: str                   # "base64 block", "hex block", "random text", "text after NUL",
                                 # "oversize field", "binary data"
    size: int                    # characters / bytes of the block (or the whole value)
    severity: Severity
    known: bool = False          # known normal encoded data (Google depth map ...)
    already_reported: bool = False   # payload_scan.py scores it already
    decoded: PayloadPiece | None = None   # what the block decodes to
    preview: str = ""            # first characters of the value


class StegoMetadataResult(BaseModel):
    """What the metadata fields hold beyond normal values."""

    fields_checked: int = 0
    sources: list[str] = Field(default_factory=list)   # places that had metadata
    hits: list[MetadataHit] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# ------------------------------------------------------------- collecting --
# Each collector yields (source, field name, value). The value is str for
# text, bytes for binary (only EXIF binary tags).
def _exif_fields(img: Image.Image):
    exif = img.getexif()
    blocks = [("", dict(exif))]
    for ifd in (ExifTags.IFD.Exif, ExifTags.IFD.GPSInfo, ExifTags.IFD.Interop):
        try:
            blocks.append((ifd.name, dict(exif.get_ifd(ifd))))
        except Exception:
            continue
    for block, tags in blocks:
        names = ExifTags.GPSTAGS if block == "GPSInfo" else ExifTags.TAGS
        for tag, value in tags.items():
            if tag in SKIP_EXIF_TAGS or not isinstance(tag, int):
                continue
            name = names.get(tag, f"tag 0x{tag:04X}")
            if isinstance(value, bytes):
                if tag in XP_TAGS:
                    yield "EXIF", name, value.decode("utf-16-le", errors="replace").rstrip("\x00")
                elif tag == USER_COMMENT:
                    head, body = value[:8], value[8:]
                    text = body.decode("utf-16", errors="replace") if head.startswith(b"UNICODE") \
                        else body.decode("latin-1")
                    yield "EXIF", name, text.rstrip("\x00 ")
                else:
                    yield "EXIF", name, value
            elif isinstance(value, str):
                yield "EXIF", name, value


def _xmp_fields(data: bytes):
    for packet in _find_packets(data):
        if not packet:
            continue
        text = packet.decode("utf-8", errors="replace")
        for pattern in (_XMP_ELEMENT, _XMP_ATTRIBUTE):
            for match in pattern.finditer(text):
                yield "XMP", match[1], _XML_LINE_BREAK.sub("", match[2]).strip()


def _iptc_fields(img: Image.Image):
    try:
        raw = IptcImagePlugin.getiptcinfo(img) or {}
    except Exception:
        return
    for (record, number), value in raw.items():
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, bytes):
                try:
                    text = item.decode("utf-8")
                except UnicodeDecodeError:
                    text = item.decode("latin-1")
                yield "IPTC", f"{record}:{number}", text


def _jpeg_comments(data: bytes):
    pos = 2
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0xD9, 0xDA):              # end / image data: no more metadata
            return
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            pos += 2
            continue
        (length,) = struct.unpack(">H", data[pos + 2:pos + 4])
        if length < 2:
            return
        if marker == 0xFE:
            yield "JPEG comment", "COM", data[pos + 4:pos + 2 + length].decode("latin-1")
        pos += 2 + length


def _inflate(raw: bytes) -> bytes:
    try:
        return zlib.decompressobj().decompress(raw, MAX_TEXT)   # capped: no zip bomb
    except zlib.error:
        return b""


def _png_texts(data: bytes):
    pos = 8
    while pos + 12 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if kind == b"IEND":
            return
        keyword, _, rest = body.partition(b"\x00")
        name = keyword.decode("latin-1")
        if kind == b"tEXt":
            yield "PNG text", name, rest.decode("latin-1")
        elif kind == b"zTXt" and rest:
            yield "PNG text", name, _inflate(rest[1:]).decode("latin-1")
        elif kind == b"iTXt" and len(rest) >= 2:
            parts = rest[2:].split(b"\x00", 2)      # language, translated keyword, text
            if len(parts) == 3:
                text = _inflate(parts[2]) if rest[0] == 1 else parts[2]
                yield "PNG text", name, text.decode("utf-8", errors="replace")
        pos += 12 + length


# --------------------------------------------------------------- checking --
def char_entropy(text: str) -> float:
    """Shannon entropy in bits per character."""
    if not text:
        return 0.0
    total = len(text)
    return -sum(n / total * math.log2(n / total) for n in Counter(text).values())


def _preview(text: str) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in text[:80]).split())


def _is_known(field: str) -> bool:
    return field.lower().startswith(KNOWN_ENCODED)


def _decode_block(kind: str, block: str) -> bytes | None:
    """The bytes of a base64 / hex block, or None when it does not decode."""
    try:
        if kind == "hex block":
            block = block[: len(block) // 2 * 2][: MAX_DECODE * 2]
            return binascii.unhexlify(block)
        block = block.rstrip("=")[: MAX_DECODE // 3 * 4]
        block = block[: len(block) // 4 * 4] or block
        altchars = b"-_" if ("-" in block or "_" in block) else None
        return base64.b64decode(block + "=" * (-len(block) % 4), altchars=altchars, validate=True)
    except (binascii.Error, ValueError):
        return None


def _looks_encoded(kind: str, block: str) -> bool:
    """Rule out letter runs that only happen to use the right characters."""
    if kind == "hex block":
        # At least 2% letters a-f: rules out plain numbers, yet keeps real
        # files, whose many zero bytes become "00" (a small ZIP is ~9% letters).
        letters = sum(ch.isalpha() for ch in block)
        return 0.02 <= letters / len(block) and (block.islower() or block.isupper())
    has = (any(c.isupper() for c in block), any(c.islower() for c in block), any(c.isdigit() for c in block))
    return all(has) and char_entropy(block) >= 4.8          # paths / names stay below


def _block_hit(source: str, field: str, kind: str, block: str, value: str) -> MetadataHit | None:
    if not _looks_encoded(kind, block):
        return None
    decoded = _decode_block(kind, block)
    if not decoded:
        return None
    piece = describe(decoded, f"{kind} in {source} {field}", None, len(decoded))
    known = _is_known(field) or decoded.startswith(NORMAL_DECODED) or piece.kind == "padding"
    already = (not known and kind == "base64 block" and len(block) >= SCAN_MIN_BASE64
               and (_file_kind(decoded) is not None or piece.kind == "program code"))
    if known or already:
        severity = Severity.INFO
    elif piece.kind == "program code" or _file_kind(decoded) or piece.kind.endswith("archive"):
        severity = Severity.HIGH
    else:
        severity = Severity.MEDIUM
    return MetadataHit(source=source, field=field, issue=kind, size=len(block), severity=severity,
                       known=known, already_reported=already, decoded=piece, preview=_preview(value))


def check_value(source: str, field: str, value: str | bytes) -> list[MetadataHit]:
    """Everything odd about one field's value."""
    hits: list[MetadataHit] = []

    if isinstance(value, bytes):                     # an EXIF binary tag
        if len(value) < MIN_BINARY_TAG or len(set(value)) == 1:
            return hits                              # small, or padding (Windows writes zeros)
        piece = describe(value, f"EXIF {field}", None, len(value))
        if piece.kind == "encrypted or compressed data":
            hits.append(MetadataHit(source=source, field=field, issue="binary data", size=len(value),
                                    severity=Severity.MEDIUM, decoded=piece))
        elif _file_kind(value) or piece.kind == "program code":
            # A file or code sitting in metadata as it is: payload_scan / strings score it.
            hits.append(MetadataHit(source=source, field=field, issue="binary data", size=len(value),
                                    severity=Severity.INFO, already_reported=True, decoded=piece))
        return hits

    # Text after the zero byte that ends the value.
    head, nul, tail = value.partition("\x00")
    tail = tail.strip("\x00 ")
    if nul and len(tail) >= MIN_AFTER_NUL:
        hits.append(MetadataHit(source=source, field=field, issue="text after NUL", size=len(tail),
                                severity=Severity.MEDIUM, preview=_preview(tail)))

    # Encoded blocks.
    covered = 0
    for kind, pattern in (("hex block", _HEX), ("base64 block", _BASE64)):
        for match in pattern.finditer(value):
            if kind == "base64 block" and _HEX.fullmatch(match.group().rstrip("=")):
                continue                              # all hex: the hex check has it
            hit = _block_hit(source, field, kind, match.group(), value)
            if hit:
                hits.append(hit)
                covered += len(match.group())

    # Random-looking text not already explained by a block.
    if not covered and len(head) >= MIN_RANDOM_TEXT and not _is_known(field):
        spaces = head.count(" ") / len(head)
        if spaces < MAX_SPACE_SHARE and char_entropy(head) >= RANDOM_ENTROPY:
            hits.append(MetadataHit(source=source, field=field, issue="random text", size=len(head),
                                    severity=Severity.MEDIUM, preview=_preview(head)))

    # Oversize, when nothing else explains the size.
    if len(value) > OVERSIZE[source] and not _is_known(field) and not any(not h.known for h in hits):
        hits.append(MetadataHit(source=source, field=field, issue="oversize field", size=len(value),
                                severity=Severity.LOW, preview=_preview(value)))
    return hits


# -------------------------------------------------------------- the engine --
def analyze_stego_metadata(data: bytes) -> StegoMetadataResult:
    """Look inside every metadata field for hidden data. Never raises."""
    result = StegoMetadataResult()
    fields: list[tuple[str, str, str | bytes]] = []
    collectors = []
    try:
        with Image.open(io.BytesIO(data)) as img:
            collectors += [list(_exif_fields(img)), list(_iptc_fields(img))]
    except Exception:
        pass                                          # broken header: the byte walkers still run
    for walker in (_xmp_fields, _jpeg_comments if data[:2] == b"\xff\xd8" else None,
                   _png_texts if data[:8] == b"\x89PNG\r\n\x1a\n" else None):
        if walker is None:
            continue
        try:
            collectors.append(list(walker(data)))
        except (struct.error, IndexError, ValueError):
            continue
    for found in collectors:
        fields.extend(found[: MAX_FIELDS - len(fields)])

    result.fields_checked = len(fields)
    result.sources = list(dict.fromkeys(source for source, _, _ in fields))
    for source, field, value in fields:
        for hit in check_value(source, field, value):
            if len(result.hits) < MAX_HITS:
                result.hits.append(hit)
    result.hits.sort(key=lambda h: (-_RANK[h.severity], -h.size))
    result.findings = _findings(result)
    return result


_RANK = {Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3, Severity.CRITICAL: 4}
_WHY = {
    "base64 block": "a base64 block (any bytes written as letters)",
    "hex block": "a hex block (any bytes written as 0-9 a-f)",
    "random text": "text as mixed as encrypted data, with no spaces",
    "text after NUL": "text after the zero byte that ends the value (readers stop at the zero)",
    "oversize field": "a value far longer than this field is ever used for",
    "binary data": "binary data that looks encrypted",
}


def _where(hit: MetadataHit) -> str:
    return f"{hit.source} {hit.field}"


def _findings(result: StegoMetadataResult) -> list[Finding]:
    findings: list[Finding] = []
    evidence = {"hits": [h.model_dump(mode="json") for h in result.hits[:10]],
                "fields_checked": result.fields_checked}
    scored = [h for h in result.hits if h.severity != Severity.INFO]

    high = [h for h in scored if h.severity == Severity.HIGH]
    if high:
        first = high[0]
        findings.append(Finding(
            tool=TOOL, severity=Severity.HIGH,
            title=f"{(first.decoded.kind if first.decoded else 'file').capitalize()} hidden in {_where(first)}"[:120],
            detail=(f"The {_where(first)} field holds {_WHY[first.issue]} that decodes to "
                    f"{first.decoded.kind if first.decoded else 'a file'} ({first.decoded.size if first.decoded else 0:,} "
                    "bytes). No camera or editor writes that into a metadata field. Nothing was opened or run."),
            evidence=evidence,
        ))

    medium = [h for h in scored if h.severity == Severity.MEDIUM]
    if medium:
        first = medium[0]
        others = len(medium) - 1
        what = f" It decodes to {first.decoded.kind} ({first.decoded.size:,} bytes)." if first.decoded else ""
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title=f"Encoded data hidden in {_where(first)}"[:120] if first.issue.endswith("block")
            else f"Hidden data in {_where(first)}"[:120],
            detail=(f"The {_where(first)} field holds {_WHY[first.issue]}, {first.size:,} characters long.{what}"
                    + (f" {others} more field{'s' if others > 1 else ''} hold{'' if others > 1 else 's'} hidden data too." if others else "")
                    + " Metadata fields normally hold short readable values; this is how hiding tools tuck a "
                    "secret into a photo."),
            evidence=evidence,
        ))

    low = [h for h in scored if h.severity == Severity.LOW]
    if low and not (high or medium):
        first = low[0]
        findings.append(Finding(
            tool=TOOL, severity=Severity.LOW,
            title=f"Unusually large metadata field: {_where(first)}"[:120],
            detail=(f"{_where(first)} is {first.size:,} characters long, far more than it is normally used for. "
                    "Nothing encoded was found in it, so it may just be a long note, but it is room to hide data."),
            evidence=evidence,
        ))

    if not findings:
        known = [h for h in result.hits if h.known]
        reported = [h for h in result.hits if h.already_reported]
        extra = ""
        if known:
            extra += " Normal encoded data kept by apps: " + ", ".join(dict.fromkeys(_where(h) for h in known)) + "."
        if reported:
            extra += " A file or code found here is already reported under Hidden files."
        findings.append(Finding(
            tool=TOOL, severity=Severity.INFO,
            title="Nothing hidden inside the metadata fields" if result.fields_checked else "No metadata to look into",
            detail=(f"Checked {result.fields_checked} field(s) in {', '.join(result.sources) or 'no metadata block'} "
                    "for base64 / hex blocks, random-looking text, text after the end of a value and oversize "
                    "fields." + extra),
            evidence=evidence,
        ))
    return findings
