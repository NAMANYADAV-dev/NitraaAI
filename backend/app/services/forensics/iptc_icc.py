"""
iptc_icc.py  -  Metadata upgrade: IPTC (captions, credits) and the ICC colour
profile.

WHAT IT DOES:
    `analyze_iptc(data)` reads the IPTC block that news agencies,
    photographers, photo libraries and Facebook write: title, caption,
    keywords, author, credit, source, copyright, city, country, the date it
    was created and the program that wrote it. (JPEG: APP13 "Photoshop 3.0"
    8BIM resource; TIFF: tag 33723. Pillow finds it in both.)

    `analyze_icc(data)` reads the ICC colour profile: the small block that
    tells screens how to show the colours. Its name ("Display P3",
    "sRGB IEC61966-2.1", "GIMP built-in sRGB"), who made it and when, and
    the device it was made for. Cameras, phones and editors each embed
    their own, so it is a clue to which of them saved the picture LAST.
    Parsed by hand from the profile's header and tag table (no colour
    engine runs on the uploaded bytes).

FINDINGS:
    IPTC  INFO "IPTC data found ..."          (who / copyright, when present)
          LOW  "IPTC says it was made with X" (X = an editing app)
    ICC   INFO "Colour profile: <name>"
          LOW  "Colour profile made by X"     (X = an editing app named in it)
    The LOW ones are dropped by metadata.py when EXIF or XMP already named
    an editor, so one editor is not counted three times.

SAFETY:
    Every length and offset is checked against the block before use, blocks
    over MAX_BLOCK are not read, and every text is cut to MAX_VALUE.
"""

import datetime as dt
import io
import struct

from PIL import Image, IptcImagePlugin
from pydantic import BaseModel, Field

import app.core.heif  # noqa: F401  (lets Pillow open HEIC, for its ICC profile)
from app.schemas.finding import Finding, Severity
from app.services.forensics.xmp import EDITORS

MAX_BLOCK = 1024 * 1024      # ICC or IPTC block larger than this: not read
MAX_VALUE = 300              # characters kept per text
MAX_LIST = 20                # keywords / authors kept

# ------------------------------------------------------------------ IPTC --
# IPTC record 2 ("application record") datasets we show: number -> label.
IPTC_FIELDS: dict[int, str] = {
    5: "Title",
    105: "Headline",
    120: "Caption",
    122: "Caption writer",
    25: "Keywords",
    80: "Author",
    85: "Author's title",
    110: "Credit",
    115: "Source",
    116: "Copyright",
    55: "Date created",
    60: "Time created",
    90: "City",
    92: "Sub-location",
    95: "State / province",
    101: "Country",
    100: "Country code",
    103: "Job ID",
    40: "Special instructions",
    65: "Program",
    70: "Program version",
}
REPEATING = {25, 80}         # keywords and authors may appear many times


class IptcResult(BaseModel):
    """What the IPTC block says (empty when there is none)."""

    present: bool = False
    fields: dict[str, str] = Field(default_factory=dict)   # label -> text, in IPTC_FIELDS order
    keywords: list[str] = Field(default_factory=list)
    authors: list[str] = Field(default_factory=list)
    copyright: str | None = None
    program: str | None = None
    findings: list[Finding] = Field(default_factory=list)


def _text(raw: bytes) -> str:
    """IPTC text: UTF-8 when it decodes as UTF-8 (files that say so, and most
    modern ones), else Latin-1 (older files). Control characters removed,
    cut to MAX_VALUE."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    text = "".join(ch for ch in text if ch.isprintable() or ch == " ").strip()
    return text[:MAX_VALUE]


def _iptc_date(date: str | None, time: str | None) -> str | None:
    """"20240301" + "102000+0530" -> "2024-03-01 10:20:00 +05:30"."""
    if not date or len(date) != 8 or not date.isdigit():
        return None
    out = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    if time and len(time) >= 6 and time[:6].isdigit():
        out += f" {time[:2]}:{time[2:4]}:{time[4:6]}"
        zone = time[6:]
        if len(zone) == 5 and zone[0] in "+-" and zone[1:].isdigit():
            out += f" {zone[:3]}:{zone[3:]}"
    return out


def analyze_iptc(data: bytes) -> IptcResult:
    """Read the IPTC block. Never raises: a broken block is simply absent."""
    result = IptcResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            raw = IptcImagePlugin.getiptcinfo(img)
    except Exception:
        return result
    if not raw:
        return result
    if sum(len(v) if isinstance(v, bytes) else sum(len(x) for x in v) for v in raw.values()) > MAX_BLOCK:
        return result

    values: dict[int, list[str]] = {}
    for (record, number), value in raw.items():
        if record != 2 or number not in IPTC_FIELDS:
            continue
        items = value if isinstance(value, list) else [value]
        texts = [_text(item) for item in items[:MAX_LIST] if isinstance(item, bytes)]
        texts = [t for t in texts if t]
        if texts:
            values[number] = texts if number in REPEATING else texts[:1]
    if not values:
        return result

    result.present = True
    result.keywords = values.get(25, [])
    result.authors = values.get(80, [])
    result.copyright = (values.get(116) or [None])[0]
    program = (values.get(65) or [None])[0]
    version = (values.get(70) or [None])[0]
    result.program = f"{program} {version}" if program and version else program

    for number, label in IPTC_FIELDS.items():
        if number in (60, 70):            # shown inside "Date created" / "Program"
            continue
        if number == 55:
            date = _iptc_date((values.get(55) or [None])[0], (values.get(60) or [None])[0])
            if date:
                result.fields[label] = date
        elif number == 65:
            if result.program:
                result.fields[label] = result.program
        elif number in values:
            result.fields[label] = ", ".join(values[number])

    # Findings.
    who = []
    if result.authors:
        who.append(f"by {', '.join(result.authors[:3])}")
    if result.copyright:
        who.append(f"© {result.copyright}")
    result.findings.append(Finding(
        tool="metadata",
        severity=Severity.INFO,
        title=("IPTC data found" + (f", {'; '.join(who)}" if who else ""))[:120],
        detail=(
            "IPTC is the caption and credit block that news agencies, photographers and photo libraries fill in. "
            f"It has: {', '.join(result.fields)}. Anyone can write or change it, so it says who CLAIMS the photo."
        ),
        evidence={"fields": list(result.fields)},
    ))
    if result.program and any(name in result.program.lower() for name in EDITORS):
        result.findings.append(Finding(
            tool="metadata",
            severity=Severity.LOW,
            title=f"IPTC says it was made with {result.program}"[:120],
            detail=(
                f"The IPTC \"originating program\" is {result.program}, an editing app. The photo was at least "
                "opened and saved there; that does not show what was changed."
            ),
            evidence={"program": result.program},
        ))
    return result


# ------------------------------------------------------------------- ICC --
# 4-letter signatures in the ICC header -> who that is. Only well-known ones.
SIGNATURES: dict[str, str] = {
    "appl": "Apple", "APPL": "Apple", "ADBE": "Adobe", "MSFT": "Microsoft", "GOOG": "Google",
    "lcms": "Little CMS", "HP  ": "Hewlett-Packard", "Lino": "Linotype", "KODA": "Kodak",
    "CANO": "Canon", "NKON": "Nikon", "SONY": "Sony", "FUJI": "Fujifilm", "EPSO": "Epson",
    "SAMS": "Samsung", "argl": "ArgyllCMS", "LOGO": "X-Rite", "XRCM": "X-Rite", "SGI ": "SGI",
}
DEVICE_CLASSES = {
    "scnr": "Input device (camera or scanner)", "mntr": "Display", "prtr": "Printer",
    "link": "Device link", "spac": "Colour space", "abst": "Abstract", "nmcl": "Named colour",
}


class IccResult(BaseModel):
    """The ICC colour profile (empty when there is none)."""

    present: bool = False
    readable: bool = False
    size: int = 0
    description: str | None = None     # "Display P3"
    copyright: str | None = None
    made_by: str | None = None         # profile creator, "Apple" (else the raw signature)
    device_maker: str | None = None    # device manufacturer
    device_model: str | None = None
    cmm: str | None = None             # colour engine it was made for
    version: str | None = None         # "4.0"
    device_class: str | None = None    # "Display"
    color_space: str | None = None     # "RGB"
    created: str | None = None         # "2022-01-01 00:00:00"
    findings: list[Finding] = Field(default_factory=list)


def _sig(raw: bytes) -> str | None:
    """A 4-byte signature as text, or None when empty / not printable."""
    if raw in (b"\x00\x00\x00\x00", b"    ") or not all(32 <= b < 127 for b in raw):
        return None
    return raw.decode("ascii")


def _who(sig: str | None) -> str | None:
    return None if sig is None else SIGNATURES.get(sig, sig.strip())


def _icc_text(profile: bytes, offset: int, size: int) -> str | None:
    """Text from a 'desc' (v2), 'mluc' (v4) or 'text' tag. Bounds-checked."""
    if offset < 0 or size < 12 or offset + size > len(profile):
        return None
    tag = profile[offset:offset + size]
    kind = tag[:4]
    try:
        if kind == b"desc":
            (count,) = struct.unpack(">I", tag[8:12])
            raw = tag[12:12 + min(count, size - 12)]
            text = raw.split(b"\x00", 1)[0].decode("latin-1")
        elif kind == b"text":
            text = tag[8:].split(b"\x00", 1)[0].decode("latin-1")
        elif kind == b"mluc":
            records, record_size = struct.unpack(">II", tag[8:16])
            if records < 1 or record_size < 12:
                return None
            length, start = struct.unpack(">II", tag[16 + 4:16 + 12])   # first record (usually English)
            if start + length > len(tag):
                return None
            text = tag[start:start + length].decode("utf-16-be", errors="replace")
        else:
            return None
    except (struct.error, UnicodeDecodeError):
        return None
    text = "".join(ch for ch in text if ch.isprintable()).strip()
    return text[:MAX_VALUE] or None


def _parse_icc(profile: bytes, result: IccResult) -> None:
    """Header (128 bytes) and the desc / cprt / dmnd / dmdd tags."""
    if len(profile) < 132 or profile[36:40] != b"acsp":
        return
    result.cmm = _who(_sig(profile[4:8]))
    major, minor = profile[8], profile[9] >> 4
    result.version = f"{major}.{minor}"
    device_class = _sig(profile[12:16])
    result.device_class = DEVICE_CLASSES.get(device_class or "", device_class)
    space = _sig(profile[16:20])
    result.color_space = space.strip() if space else None
    try:
        year, month, day, hour, minute, second = struct.unpack(">6H", profile[24:36])
        if year:
            result.created = dt.datetime(year, month, day, hour, minute, second).strftime("%Y-%m-%d %H:%M:%S")
    except (struct.error, ValueError):
        pass
    result.device_maker = _who(_sig(profile[48:52]))
    model = _sig(profile[52:56])
    result.device_model = model.strip() if model else None
    result.made_by = _who(_sig(profile[80:84]))

    (count,) = struct.unpack(">I", profile[128:132])
    texts: dict[bytes, str] = {}
    for i in range(min(count, 100)):
        entry = 132 + i * 12
        if entry + 12 > len(profile):
            break
        sig, offset, size = struct.unpack(">4sII", profile[entry:entry + 12])
        if sig in (b"desc", b"cprt", b"dmnd", b"dmdd") and sig not in texts:
            text = _icc_text(profile, offset, size)
            if text:
                texts[sig] = text
    result.description = texts.get(b"desc")
    result.copyright = texts.get(b"cprt")
    result.device_maker = texts.get(b"dmnd") or result.device_maker
    result.device_model = texts.get(b"dmdd") or result.device_model
    result.readable = True


def analyze_icc(data: bytes) -> IccResult:
    """Read the embedded ICC profile. Never raises."""
    result = IccResult()
    try:
        with Image.open(io.BytesIO(data)) as img:
            profile = img.info.get("icc_profile")
    except Exception:
        return result
    if not isinstance(profile, bytes) or not profile:
        return result
    result.present = True
    result.size = len(profile)
    if len(profile) <= MAX_BLOCK:          # bigger: not read, reported below
        try:
            _parse_icc(profile, result)
        except Exception:
            result = IccResult(present=True, size=len(profile))

    if not result.readable:
        result.findings.append(Finding(
            tool="metadata",
            severity=Severity.INFO,
            title="Colour profile is unreadable",
            detail="The file has an ICC colour profile, but it is broken or too large, so it was not read.",
            evidence={"size": result.size},
        ))
        return result

    name = result.description or "unnamed"
    by = f" (made by {result.made_by})" if result.made_by else ""
    result.findings.append(Finding(
        tool="metadata",
        severity=Severity.INFO,
        title=f"Colour profile: {name}"[:120],
        detail=(
            f"The picture carries the ICC colour profile \"{name}\"{by}. Cameras, phones and editors each embed "
            "their own, so it hints at which of them saved the picture last."
        ),
        evidence={"description": result.description, "made_by": result.made_by, "created": result.created},
    ))
    named = " ".join(t for t in (result.description, result.copyright) if t).lower()
    editor = next((n for n in EDITORS if n in named), None)
    if editor:
        result.findings.append(Finding(
            tool="metadata",
            severity=Severity.LOW,
            title=f"Colour profile made by {editor.title()}"[:120],
            detail=(
                f"The colour profile's name or copyright names {editor.title()}, an editing app, so the picture "
                "was saved there. That does not show what was changed."
            ),
            evidence={"description": result.description, "copyright": result.copyright},
        ))
    return result
