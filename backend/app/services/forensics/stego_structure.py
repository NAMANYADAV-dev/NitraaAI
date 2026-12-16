"""
stego_structure.py  -  steganography engine 3 of 6 (Structure): how the
FILE is built, block by block, and files hidden between or after the blocks.

WHAT IT DOES:
    `analyze_stego_structure(data)` walks the file the way a decoder does:

    PNG   a signature, then chunks: [length 4][type 4][data][CRC 4].
          - every chunk's CRC (checksum) is checked: a wrong one means the
            chunk was changed by hand or by a hiding tool;
          - every chunk type is looked up: the standard ones, and those
            known apps write (Apple iDOT, C2PA caBX, Fireworks ...). An
            unknown chunk is listed; a big unknown one (1 KB and up) is a
            place to keep data that every viewer skips.
    JPEG  FF D8, then segments FF xx [length 2][data], the compressed scan
          data after FF DA, and FF D9 at the end.
          - every APPn segment's name is read (Exif, JFIF, XMP, ICC, MPF,
            Photoshop, Adobe, C2PA ...) and listed;
          - bytes slipped BETWEEN two segments (where the next FF marker
            must be) are counted: decoders skip them, nothing writes them.
    Both  binwalk-style CARVING: the whole file is searched for the start
          of another file (ZIP, RAR, 7z, PDF, EXE, ELF, Mach-O, Java, HTML,
          gzip) in the image data, in gaps and after the end, the way the
          binwalk tool finds a ZIP inside a JPEG. Its own code is not run:
          binwalk's extractor once had a remote-code bug (CVE-2022-4510).

WHAT IT LEAVES TO OTHER TOOLS (no double counting):
    - Files and base64 INSIDE metadata blocks: payload_scan.py (strings).
    - "N bytes after the end of the image": strings.py says that already
      (MEDIUM). This engine only adds WHICH file it is when one starts
      there. Recognised phone data after the end (an embedded JPEG depth
      map, a motion-photo video, a Samsung block: trailer.py) is skipped.

SEVERITY:
    a file found by carving                 HIGH   (a hiding tool: malicious)
    a wrong chunk CRC, bytes between JPEG
    segments, a big unknown PNG chunk       MEDIUM (suspicious)
    otherwise                               INFO   (lists what was walked)

SAFETY:
    The file is only read, never unpacked or run. Walks stop at the file's
    end or after MAX_BLOCKS blocks, so a crafted file cannot loop forever.
"""

import struct
import zlib

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.payload_scan import FILE_SIGNATURES, _file_kind
from app.services.forensics.trailer import read_trailer

TOOL = "stego-structure"

MAX_BLOCKS = 10_000           # chunks / segments walked at most
MAX_CARVED = 10               # carved files reported at most
BIG_UNKNOWN_CHUNK = 1024      # bytes: an unknown PNG chunk this big is a hiding place
MIN_GAP = 1                   # any non-padding byte between JPEG segments counts

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# PNG chunk types: the standard (PNG 3rd edition, APNG) and those known apps write.
PNG_KNOWN = {
    # critical
    b"IHDR", b"PLTE", b"IDAT", b"IEND",
    # standard ancillary
    b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sBIT", b"sRGB", b"cICP", b"mDCV", b"cLLI", b"mDCv", b"cLLi",
    b"tEXt", b"zTXt", b"iTXt", b"bKGD", b"hIST", b"pHYs", b"sPLT", b"eXIf", b"tIME",
    b"acTL", b"fcTL", b"fdAT", b"oFFs", b"pCAL", b"sCAL", b"sTER", b"gIFg", b"gIFx", b"gIFt", b"fRAc", b"dSIG",
    # apps
    b"iDOT",   # Apple: split image data for faster decoding
    b"CgBI",   # Apple: iOS-optimised PNG
    b"caBX",   # C2PA Content Credentials
    b"vpAg",   # ImageMagick virtual page
    b"mkBF", b"mkTS", b"mkBS", b"mkBT", b"prVW",   # Adobe Fireworks
    b"npTc", b"npLb", b"npOl",                     # Android nine-patch
    b"orNT",   # orientation (some cameras / apps)
}

# JPEG APPn segment names (the text at the start of the segment).
JPEG_APP_NAMES = {
    b"JFIF": "JFIF", b"JFXX": "JFIF extension", b"Exif": "EXIF",
    b"http://ns.adobe.com/xap/1.0/": "XMP", b"http://ns.adobe.com/xmp/extension/": "XMP (extended)",
    b"ICC_PROFILE": "ICC colour profile", b"Photoshop 3.0": "Photoshop / IPTC", b"Adobe": "Adobe",
    b"Ducky": "Photoshop 'Save for Web'", b"MPF": "Multi-picture (MPF)", b"FPXR": "FlashPix",
    b"JP": "C2PA / JUMBF", b"urn:iso:std:iso:ts:21496:-1": "HDR gain map (ISO 21496)",
    b"HDR_RI": "HDR gain map", b"QVCI": "Casio", b"AROT": "Apple",
}

# Signatures searched by carving: the file list of payload_scan.py plus gzip.
GZIP = b"\x1f\x8b\x08"
CARVE_SIGNATURES = [sig for sig, _, _ in FILE_SIGNATURES] + [GZIP]


class Block(BaseModel):
    """One PNG chunk or JPEG segment."""

    kind: str                 # "IHDR", "tEXt" ... / "APP1", "DQT", "SOS" ...
    name: str = ""            # what it is, e.g. "EXIF", "unknown chunk"
    offset: int
    size: int                 # bytes, the whole block
    known: bool = True
    crc_ok: bool | None = None   # PNG only


class CarvedFile(BaseModel):
    """The start of another file found inside this one."""

    kind: str                 # "ZIP archive (or Office / JAR file)" ...
    offset: int
    where: str                # "inside the image data", "between blocks", "after the end of the image"


class StegoStructureResult(BaseModel):
    """What walking the file's blocks found."""

    applicable: bool = False
    file_type: str = ""                 # "PNG" or "JPEG"
    blocks: list[Block] = Field(default_factory=list)
    image_end: int | None = None        # where the image's end marker ends (None = not found)
    bytes_after_end: int = 0
    gap_bytes: int = 0                  # JPEG: bytes between segments
    gap_ranges: list[tuple[int, int]] = Field(default_factory=list)   # where they are (start, end)
    bad_crc: list[str] = Field(default_factory=list)
    unknown_blocks: list[str] = Field(default_factory=list)
    carved: list[CarvedFile] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


# --------------------------------------------------------------------- PNG --
def walk_png(data: bytes, result: StegoStructureResult) -> list[tuple[int, int]]:
    """Walk the chunks; returns the IDAT data ranges (image data)."""
    image_ranges: list[tuple[int, int]] = []
    pos, size = len(PNG_SIGNATURE), len(data)
    while pos + 12 <= size and len(result.blocks) < MAX_BLOCKS:
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        start, end = pos + 8, pos + 8 + length
        if end + 4 > size:
            break                                   # chunk runs past the file: stop
        crc_ok = zlib.crc32(data[pos + 4:end]) & 0xFFFFFFFF == struct.unpack(">I", data[end:end + 4])[0]
        name = kind.decode("latin-1")
        known = kind in PNG_KNOWN
        result.blocks.append(Block(kind=name, name="" if known else "unknown chunk", offset=pos,
                                   size=length + 12, known=known, crc_ok=crc_ok))
        if not crc_ok:
            result.bad_crc.append(name)
        if not known:
            result.unknown_blocks.append(name)
        if kind == b"IDAT":
            image_ranges.append((start, end))
        pos = end + 4
        if kind == b"IEND":
            result.image_end = pos
            break
    return image_ranges


# -------------------------------------------------------------------- JPEG --
def _app_name(segment: bytes) -> str | None:
    for prefix, name in JPEG_APP_NAMES.items():
        if segment.startswith(prefix):
            return name
    return None


def walk_jpeg(data: bytes, result: StegoStructureResult) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Walk the segments; returns (scan data ranges, gap ranges)."""
    scans: list[tuple[int, int]] = []
    gaps: list[tuple[int, int]] = []
    pos, size = 2, len(data)
    while pos + 2 <= size and len(result.blocks) < MAX_BLOCKS:
        if data[pos] != 0xFF:
            # Not a marker where one must be: count the slipped-in bytes, then
            # carry on at the next real marker.
            nxt = pos
            while nxt + 1 < size and not (data[nxt] == 0xFF and data[nxt + 1] not in (0x00, 0xFF)):
                nxt += 1
            gaps.append((pos, nxt))
            result.gap_bytes += nxt - pos
            pos = nxt
            if pos + 1 >= size:
                break
            continue
        marker = data[pos + 1]
        if marker == 0xFF:                          # fill byte before a marker
            pos += 1
            continue
        if marker == 0xD9:                          # end of image
            result.blocks.append(Block(kind="EOI", name="end of image", offset=pos, size=2))
            result.image_end = pos + 2
            break
        if 0xD0 <= marker <= 0xD7 or marker in (0x01, 0xD8):
            pos += 2
            continue
        if pos + 4 > size:
            break
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        end = min(size, pos + 2 + length)
        if 0xE0 <= marker <= 0xEF:
            name = _app_name(data[pos + 4:pos + 4 + 40])
            label = f"APP{marker - 0xE0}"
            result.blocks.append(Block(kind=label, name=name or "unknown app data", offset=pos,
                                       size=length + 2, known=name is not None))
            if name is None:
                result.unknown_blocks.append(label)
        else:
            label = {0xDB: "DQT", 0xC4: "DHT", 0xDD: "DRI", 0xDA: "SOS", 0xFE: "COM"}.get(
                marker, "SOF" if 0xC0 <= marker <= 0xCF else f"FF{marker:02X}")
            result.blocks.append(Block(kind=label, offset=pos, size=length + 2))
        if marker == 0xDA:                          # compressed data until the next real marker
            scan = end
            while scan + 1 < size:
                if data[scan] == 0xFF and data[scan + 1] != 0x00 and not 0xD0 <= data[scan + 1] <= 0xD7:
                    break
                scan += 1
            scans.append((end, scan))
            pos = scan
            continue
        pos = end
    return scans, gaps


# ----------------------------------------------------------------- carving --
def _is_gzip(chunk: bytes) -> bool:
    """A real gzip start, not 3 chance bytes in compressed image data (seen in
    real wallpapers): valid header fields AND the first bytes decompress."""
    if len(chunk) < 18 or not chunk.startswith(GZIP):
        return False
    flags, extra, os_byte = chunk[3], chunk[8], chunk[9]
    if flags & 0xE0 or extra not in (0, 2, 4) or not (os_byte <= 13 or os_byte == 255):
        return False
    try:
        zlib.decompressobj(31).decompress(chunk, 64)
    except zlib.error:
        return False
    return True


def carve(data: bytes, ranges: list[tuple[int, int, str]]) -> list[CarvedFile]:
    """Files whose signature starts inside the given (start, end, where) ranges."""
    found: list[CarvedFile] = []
    for start, end, where in ranges:
        for signature in CARVE_SIGNATURES:
            pos = data.find(signature, start, end)
            while pos != -1 and len(found) < MAX_CARVED:
                chunk = data[pos:pos + 4096]
                kind = _file_kind(chunk) or ("gzip archive" if _is_gzip(chunk) else None)
                if kind and not any(c.offset == pos for c in found):
                    found.append(CarvedFile(kind=kind, offset=pos, where=where))
                    break                            # one per type per range
                pos = data.find(signature, pos + 1, end)
    return sorted(found, key=lambda c: c.offset)


def _trailer_unknown_ranges(data: bytes, image_end: int) -> list[tuple[int, int]]:
    """The parts after the end that are NOT recognised phone data."""
    trailer = read_trailer(data[image_end:])
    known = sorted((image_end + p.offset, image_end + p.offset + p.size) for p in trailer.pieces)
    ranges, pos = [], image_end
    for start, end in known:
        if start > pos:
            ranges.append((pos, start))
        pos = max(pos, end)
    if pos < len(data):
        ranges.append((pos, len(data)))
    return ranges


# -------------------------------------------------------------------- main --
def analyze_stego_structure(data: bytes) -> StegoStructureResult:
    """Walk a PNG or JPEG block by block and carve hidden files."""
    result = StegoStructureResult()
    try:
        if data.startswith(PNG_SIGNATURE):
            result.file_type = "PNG"
            image = walk_png(data, result)
            gaps: list[tuple[int, int]] = []
        elif data.startswith(b"\xff\xd8"):
            result.file_type = "JPEG"
            image, gaps = walk_jpeg(data, result)
            result.gap_ranges = gaps
        else:
            return result                             # other formats: not walked
    except (struct.error, IndexError):
        return result
    result.applicable = True

    ranges = [(s, e, "inside the image data") for s, e in image]
    ranges += [(s, e, "between blocks") for s, e in gaps]
    if result.image_end is not None and result.image_end < len(data):
        result.bytes_after_end = len(data) - result.image_end
        ranges += [(s, e, "after the end of the image") for s, e in _trailer_unknown_ranges(data, result.image_end)]
    result.carved = carve(data, ranges)
    result.findings = _findings(result)
    return result


def _findings(result: StegoStructureResult) -> list[Finding]:
    findings: list[Finding] = []
    evidence = {"file_type": result.file_type, "blocks": len(result.blocks),
                "carved": [c.model_dump() for c in result.carved], "bad_crc": result.bad_crc,
                "unknown_blocks": result.unknown_blocks, "gap_bytes": result.gap_bytes}

    if result.carved:
        first = result.carved[0]
        kinds = ", ".join(dict.fromkeys(f"{c.kind} ({c.where})" for c in result.carved))
        findings.append(Finding(
            tool=TOOL, severity=Severity.HIGH,
            title=f"A {first.kind} is hidden {first.where}"[:120],
            detail=(f"Walking the file block by block (as the binwalk tool does) found the start of another file at "
                    f"byte {first.offset:,}: {kinds}. Image viewers never show it, but it can be cut out and opened "
                    "later. Nothing was unpacked or run."),
            evidence=evidence,
        ))

    if result.bad_crc:
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title=f"Wrong checksum in PNG chunk {', '.join(dict.fromkeys(result.bad_crc))}"[:120],
            detail=("Every PNG chunk ends with a checksum of its own bytes, which every program that saves a PNG "
                    "writes correctly. A wrong one means the chunk's bytes were changed afterwards, by hand or by "
                    "a tool that hides data."),
            evidence=evidence,
        ))

    big_unknown = [b for b in result.blocks if result.file_type == "PNG" and not b.known and b.size >= BIG_UNKNOWN_CHUNK]
    if big_unknown:
        names = ", ".join(dict.fromkeys(f"'{b.kind}' ({b.size:,} bytes)" for b in big_unknown))
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title="Large unknown chunk in the PNG"[:120],
            detail=(f"The PNG holds chunks no standard or known app defines: {names}. Viewers skip chunks they do "
                    "not know, so a big one is a place to keep data nobody sees."),
            evidence=evidence,
        ))

    if result.gap_bytes >= MIN_GAP:
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title=f"{result.gap_bytes:,} bytes slipped in between JPEG blocks",
            detail=("Between two JPEG blocks the next block's FF marker must follow at once. These bytes sit "
                    "where no block is: decoders skip them, and no camera or editor writes them. It is a known "
                    "way to tuck data into a JPEG."),
            evidence=evidence,
        ))

    if not findings:
        unknown = sorted(set(result.unknown_blocks))
        findings.append(Finding(
            tool=TOOL, severity=Severity.INFO,
            title=f"The {result.file_type} is built normally",
            detail=(f"Walked {len(result.blocks)} blocks: "
                    + ("every checksum is right" if result.file_type == "PNG" else "every block is where it belongs")
                    + ", nothing sits between them and no other file starts inside the image."
                    + (f" Blocks of other apps, kept as they are: {', '.join(unknown)}." if unknown else "")),
            evidence=evidence,
        ))
    return findings
