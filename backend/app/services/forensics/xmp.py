"""
xmp.py  -  Metadata upgrade: XMP, where editors write their history.

WHAT IT DOES:
    Besides EXIF, many files carry an XMP packet: a block of XML that Adobe
    apps (Photoshop, Lightroom, Camera Raw), many phones and AI image tools
    fill in. `analyze_xmp(data)` finds it, reads it SAFELY and returns an
    XmpResult:
        creator_tool   "Adobe Photoshop 25.0 (Windows)"
        dates          created / modified / metadata changed
        document IDs   this file, the file it was first saved from
        history        every save: action, when, which app, what changed
        ancestors      other files Photoshop used inside this one
        camera_raw     developed in Camera Raw / Lightroom?
        ai_source      the IPTC "digital source type" label (made by AI?)
        packet         the XML itself (cut short), for the "raw XMP" view
    plus Findings.

WHY IT MATTERS FOR FORENSICS:
    - xmpMM:History is the strongest metadata evidence there is: Photoshop
      writes one entry per save ("saved 2024-03-01 10:22 by Adobe Photoshop
      25.0, changed /"). EXIF only says who saved LAST; XMP says every time.
    - photoshop:DocumentAncestors lists other files whose content was
      placed or pasted into this one: a direct sign of a composite (HIGH).
    - Iptc4xmpExt:DigitalSourceType is the industry label for AI images
      ("trainedAlgorithmicMedia" = made by AI, "compositeWithTrained..." =
      edited with AI, e.g. Generative Fill). Google, Adobe and others write
      it. A label can be removed, so NO label proves nothing.
    - OriginalDocumentID / DerivedFrom tie a file to the one it came from.

WHERE XMP LIVES (all searched):
    JPEG  APP1 "http://ns.adobe.com/xap/1.0/" (the main packet), plus
          APP1 "http://ns.adobe.com/xmp/extension/" chunks ("extended XMP",
          used for big histories): joined back together by their GUID.
    PNG   iTXt chunk "XML:com.adobe.xmp", plain or zlib-compressed.
    WebP / TIFF / GIF and others: the packet is plain text inside the file,
          found by its <x:xmpmeta> ... </x:xmpmeta> markers.

SAFETY (the XML is written by whoever made the file):
    - A packet with <!DOCTYPE or <!ENTITY is refused before parsing, so no
      "billion laughs" entity bomb and no external entity can be used.
    - Size limits on every step (packet, decompression, extended chunks).
    - Every value is cleaned (control characters removed, length capped)
      and lists are capped. A broken packet just means "XMP unreadable".
"""

import re
import struct
import zlib
from typing import Any
from xml.etree import ElementTree as ET

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "metadata"          # XMP is metadata: same tool as EXIF in scoring

MAX_PACKET = 4 * 1024 * 1024       # largest XMP we parse (bytes)
MAX_SHOWN = 20_000                 # characters of the packet kept for the raw view
MAX_VALUE = 300
MAX_EVENTS = 50                    # history entries kept
MAX_LIST = 10                      # creators, ancestors shown, namespaces ...
MAX_NAMESPACES = 30

JPEG_MAIN = b"http://ns.adobe.com/xap/1.0/\x00"
JPEG_EXTENDED = b"http://ns.adobe.com/xmp/extension/\x00"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_KEYWORD = b"XML:com.adobe.xmp"
PACKET = re.compile(rb"<x:x[ma]pmeta[\s>].*?</x:x[ma]pmeta>", re.DOTALL)
UNSAFE = re.compile(rb"<!(DOCTYPE|ENTITY)", re.IGNORECASE)

NS = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "xmp": "http://ns.adobe.com/xap/1.0/",
    "xmpMM": "http://ns.adobe.com/xap/1.0/mm/",
    "stEvt": "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#",
    "stRef": "http://ns.adobe.com/xap/1.0/sType/ResourceRef#",
    "photoshop": "http://ns.adobe.com/photoshop/1.0/",
    "crs": "http://ns.adobe.com/camera-raw-settings/1.0/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "Iptc4xmpExt": "http://iptc.org/std/Iptc4xmpExt/2008-02-29/",
    "exif": "http://ns.adobe.com/exif/1.0/",
    "xmpNote": "http://ns.adobe.com/xmp/note/",
}
# Well-known prefixes for the namespaces list (anything else shows its URI).
KNOWN_PREFIXES = {uri: prefix for prefix, uri in NS.items()} | {
    "http://ns.adobe.com/tiff/1.0/": "tiff",
    "http://ns.google.com/photos/1.0/camera/": "GCamera",
    "http://ns.google.com/photos/1.0/container/": "GContainer",
    "http://ns.adobe.com/xap/1.0/g/img/": "xmpGImg",
    "http://ns.apple.com/ImageIO/1.0/": "apple",
    "http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/": "Iptc4xmpCore",
    "http://ns.adobe.com/xap/1.0/rights/": "xmpRights",
    "http://ns.adobe.com/lightroom/1.0/": "lr",
    "http://cipa.jp/exif/1.0/": "exifEX",
    "http://ns.adobe.com/photoshop/1.0/panorama-profile": "photoshop-panorama",
}

# Apps whose name in CreatorTool / history means "went through an editor".
EDITORS = (
    "photoshop", "lightroom", "camera raw", "gimp", "snapseed", "picsart", "canva", "affinity",
    "paint.net", "pixelmator", "facetune", "meitu", "photoscape", "photopea", "luminar",
    "capture one", "illustrator", "darktable", "rawtherapee", "lightroom classic",
)
# AI image generators that write their name into CreatorTool.
AI_TOOLS = (
    "firefly", "midjourney", "dall-e", "dall·e", "dalle", "stable diffusion", "imagen",
    "leonardo", "ideogram", "flux", "gemini", "chatgpt", "openai", "bing image creator",
)

# IPTC Digital Source Type codes (cv.iptc.org/newscodes/digitalsourcetype/):
# code -> (severity, title, detail)
SOURCE_TYPES: dict[str, tuple[Severity, str, str]] = {
    "trainedAlgorithmicMedia": (
        Severity.HIGH, "Labelled as made by AI",
        "The file's IPTC label says the picture was created by a generative AI model "
        "(digital source type \"trainedAlgorithmicMedia\").",
    ),
    "compositeWithTrainedAlgorithmicMedia": (
        Severity.HIGH, "Labelled as edited with AI",
        "The file's IPTC label says AI-generated content was mixed into it, for example "
        "with Generative Fill (\"compositeWithTrainedAlgorithmicMedia\").",
    ),
    "algorithmicallyEnhanced": (
        Severity.MEDIUM, "Labelled as changed by an algorithm",
        "The file's IPTC label says software changed the picture beyond normal "
        "corrections (\"algorithmicallyEnhanced\").",
    ),
    "algorithmicMedia": (
        Severity.MEDIUM, "Labelled as computer-generated",
        "The file's IPTC label says the picture was made purely by an algorithm, "
        "without a camera (\"algorithmicMedia\").",
    ),
    "compositeSynthetic": (
        Severity.MEDIUM, "Labelled as a composite with synthetic parts",
        "The file's IPTC label says it mixes camera images with synthetic elements (\"compositeSynthetic\").",
    ),
    "composite": (
        Severity.MEDIUM, "Labelled as a composite",
        "The file's IPTC label says it was made by combining several images (\"composite\").",
    ),
    "digitalCapture": (
        Severity.INFO, "Labelled as a camera photo",
        "The file's IPTC label says it was captured by a digital camera (\"digitalCapture\"). "
        "Like any metadata this can be written by anyone.",
    ),
}


# ---------------------------------------------------------------------------
# The result
# ---------------------------------------------------------------------------
class XmpEvent(BaseModel):
    """One entry of xmpMM:History (one save, export, conversion ...)."""

    action: str | None = None        # "created", "saved", "converted", "derived", "edited"
    when: str | None = None          # "2024-03-01T10:22:33+05:30"
    software: str | None = None      # "Adobe Photoshop 25.0 (Windows)"
    changed: str | None = None       # "/" = whole image, "/metadata", ...
    parameters: str | None = None    # "from image/png to image/jpeg"


class XmpResult(BaseModel):
    """What the XMP packet says, or present=False."""

    present: bool = False
    readable: bool = False           # False = found but broken or refused
    size: int = 0                    # bytes of XML read
    extended: bool = False           # JPEG extended XMP was joined in
    creator_tool: str | None = None
    create_date: str | None = None
    modify_date: str | None = None
    metadata_date: str | None = None
    document_id: str | None = None
    original_document_id: str | None = None
    instance_id: str | None = None
    derived_from: dict[str, str] = Field(default_factory=dict)
    history: list[XmpEvent] = Field(default_factory=list)
    history_count: int = 0           # all entries, even beyond MAX_EVENTS
    history_software: list[str] = Field(default_factory=list)   # distinct apps, in order
    photoshop_history: str | None = None      # older plain-text history
    ancestors_count: int = 0
    ancestors: list[str] = Field(default_factory=list)          # first MAX_LIST IDs
    camera_raw: bool = False         # crs: settings (Camera Raw / Lightroom)
    ai_source: str | None = None     # IPTC digital source type code, e.g. "trainedAlgorithmicMedia"
    creators: list[str] = Field(default_factory=list)
    rights: str | None = None
    description: str | None = None
    has_gps: bool = False
    namespaces: list[str] = Field(default_factory=list)         # "photoshop", "crs", "GCamera" ...
    packet: str | None = None        # the XML, cut to MAX_SHOWN characters
    findings: list[Finding] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Finding the packet
# ---------------------------------------------------------------------------
def _jpeg_packets(data: bytes) -> tuple[bytes | None, bytes | None]:
    """(main packet, joined extended packet) from a JPEG's APP1 segments."""
    main: bytes | None = None
    chunks: dict[bytes, dict[int, bytes]] = {}      # GUID -> {offset: chunk}
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker == 0xFF:                            # padding
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker in (0xDA, 0xD9):                   # image data / end: no more metadata
            break
        (length,) = struct.unpack(">H", data[pos + 2:pos + 4])
        body = data[pos + 4:pos + 2 + length]
        if marker == 0xE1:
            if body.startswith(JPEG_MAIN) and main is None:
                main = body[len(JPEG_MAIN):]
            elif body.startswith(JPEG_EXTENDED):
                rest = body[len(JPEG_EXTENDED):]
                if len(rest) > 40:
                    guid, (_, offset) = rest[:32], struct.unpack(">II", rest[32:40])
                    chunks.setdefault(guid, {})[offset] = rest[40:]
        pos += 2 + length

    extended = None
    if main and chunks:
        # The main packet names the GUID of its extension (xmpNote:HasExtendedXMP).
        match = re.search(rb"HasExtendedXMP\W{1,3}([0-9A-Fa-f]{32})", main)
        guid = match[1].upper() if match else None
        parts = chunks.get(guid) if guid else None
        if parts:
            joined = b"".join(parts[offset] for offset in sorted(parts))
            extended = joined[:MAX_PACKET]
    return main, extended


def _png_packet(data: bytes) -> bytes | None:
    """The XMP from a PNG's iTXt chunk (plain or compressed)."""
    pos = len(PNG_SIGNATURE)
    while pos + 12 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if kind == b"iTXt" and body.startswith(PNG_KEYWORD + b"\x00"):
            rest = body[len(PNG_KEYWORD) + 1:]
            if len(rest) < 2:
                return None
            compressed = rest[0] == 1
            # Skip the language tag and translated keyword (two \0-ended texts).
            parts = rest[2:].split(b"\x00", 2)
            if len(parts) < 3:
                return None
            text = parts[2]
            if compressed:
                inflater = zlib.decompressobj()
                text = inflater.decompress(text, MAX_PACKET)   # bounded: no zip bomb
            return text
        if kind == b"IEND":
            break
        pos += 12 + length
    return None


def _find_packets(data: bytes) -> tuple[bytes | None, bytes | None]:
    main = extended = None
    if data.startswith(b"\xff\xd8"):
        main, extended = _jpeg_packets(data)
    elif data.startswith(PNG_SIGNATURE):
        main = _png_packet(data)
    if main is None:                          # other formats, or a walker found nothing
        match = PACKET.search(data)
        main = match[0] if match else None
    return main, extended


# ---------------------------------------------------------------------------
# Reading it
# ---------------------------------------------------------------------------
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean(value: Any, limit: int = MAX_VALUE) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(_CONTROL.sub(" ", value).split())
    if len(text) > limit:
        text = text[:limit] + "..."
    return text or None


def _parse(packet: bytes) -> ET.Element | None:
    """The XML tree, or None if it is unsafe or broken."""
    if len(packet) > MAX_PACKET or UNSAFE.search(packet):
        return None
    start = packet.find(b"<x:x")
    if start == -1:
        start = packet.find(b"<rdf:RDF")
    if start == -1:
        return None
    end = packet.rfind(b">")
    try:
        return ET.fromstring(packet[start:end + 1])
    except ET.ParseError:
        return None


def _q(prefix: str, name: str) -> str:
    return f"{{{NS[prefix]}}}{name}"


def _descriptions(root: ET.Element) -> list[ET.Element]:
    return list(root.iter(_q("rdf", "Description")))


def _text_of(element: ET.Element) -> str | None:
    """A property's value: its text, or the first item of an rdf:Alt/Seq/Bag."""
    items = _items(element)
    if items:
        return items[0]
    return _clean(element.text)


def _items(element: ET.Element) -> list[str]:
    """The texts of rdf:li items inside a property (Seq, Bag or Alt)."""
    values = []
    for li in element.iter(_q("rdf", "li")):
        text = _clean(li.text)
        if text:
            values.append(text)
    return values


def _prop(root: ET.Element, prefix: str, name: str) -> ET.Element | str | None:
    """A property as an attribute (short form) or a child element (long form)."""
    key = _q(prefix, name)
    for desc in _descriptions(root):
        if key in desc.attrib:
            return desc.attrib[key]
        child = desc.find(key)
        if child is not None:
            return child
    return None


def _value(root: ET.Element, prefix: str, name: str) -> str | None:
    found = _prop(root, prefix, name)
    if found is None:
        return None
    return _clean(found) if isinstance(found, str) else _text_of(found)


def _fields(element: ET.Element, prefix: str) -> dict[str, str]:
    """The fields of a structure (an rdf:li or a property), in any XMP form:
    attributes, child elements, or a nested rdf:Description."""
    found: dict[str, str] = {}
    ns = NS[prefix]
    places = [element, *element.findall(_q("rdf", "Description"))]
    for place in places:
        for key, value in place.attrib.items():
            if key.startswith(f"{{{ns}}}"):
                found.setdefault(key.split("}", 1)[1], value)
        for child in place:
            if child.tag.startswith(f"{{{ns}}}") and child.text:
                found.setdefault(child.tag.split("}", 1)[1], child.text)
    return {k: v for k, v in ((k, _clean(v)) for k, v in found.items()) if v}


def _history(root: ET.Element) -> tuple[list[XmpEvent], int]:
    prop = _prop(root, "xmpMM", "History")
    if not isinstance(prop, ET.Element):
        return [], 0
    entries = list(prop.iter(_q("rdf", "li")))
    events = []
    for li in entries[:MAX_EVENTS]:
        f = _fields(li, "stEvt")
        events.append(XmpEvent(
            action=f.get("action"), when=f.get("when"), software=f.get("softwareAgent"),
            changed=f.get("changed"), parameters=f.get("parameters"),
        ))
    return events, len(entries)


def _namespaces(packet: bytes) -> list[str]:
    uris = []
    for match in re.finditer(rb'xmlns:[\w.-]+=["\']([^"\']{1,300})["\']', packet):
        uri = match[1].decode("utf-8", "replace")
        if uri not in uris:
            uris.append(uri)
    skip = {NS["rdf"], "adobe:ns:meta/"}
    return [KNOWN_PREFIXES.get(u, u) for u in uris if u not in skip][:MAX_NAMESPACES]


def _shown(packet: bytes) -> str:
    text = packet.decode("utf-8", "replace")
    text = _CONTROL.sub(" ", text).strip()
    return text[:MAX_SHOWN] + ("\n... (cut short)" if len(text) > MAX_SHOWN else "")


def _read(result: XmpResult, root: ET.Element) -> None:
    """Fill the result from one parsed packet (main first, then extended)."""
    def take(field: str, prefix: str, name: str) -> None:
        if getattr(result, field) is None:
            setattr(result, field, _value(root, prefix, name))

    take("creator_tool", "xmp", "CreatorTool")
    take("create_date", "xmp", "CreateDate")
    take("modify_date", "xmp", "ModifyDate")
    take("metadata_date", "xmp", "MetadataDate")
    take("document_id", "xmpMM", "DocumentID")
    take("original_document_id", "xmpMM", "OriginalDocumentID")
    take("instance_id", "xmpMM", "InstanceID")
    take("photoshop_history", "photoshop", "History")
    take("rights", "dc", "rights")
    take("description", "dc", "description")

    derived = _prop(root, "xmpMM", "DerivedFrom")
    if isinstance(derived, ET.Element) and not result.derived_from:
        result.derived_from = _fields(derived, "stRef")

    events, count = _history(root)
    if count > result.history_count:
        result.history, result.history_count = events, count

    ancestors = _prop(root, "photoshop", "DocumentAncestors")
    if isinstance(ancestors, ET.Element):
        ids = _items(ancestors)
        if len(ids) > result.ancestors_count:
            result.ancestors_count, result.ancestors = len(ids), ids[:MAX_LIST]

    creators = _prop(root, "dc", "creator")
    if isinstance(creators, ET.Element) and not result.creators:
        result.creators = _items(creators)[:MAX_LIST]

    source = _value(root, "Iptc4xmpExt", "DigitalSourceType")
    if source and not result.ai_source:
        result.ai_source = source.rstrip("/").rsplit("/", 1)[-1][:80]

    crs = f"{{{NS['crs']}}}"
    exif_gps = (_q("exif", "GPSLatitude"), _q("exif", "GPSLongitude"))
    for desc in _descriptions(root):
        names = [*desc.attrib, *(child.tag for child in desc)]
        if any(n.startswith(crs) for n in names):
            result.camera_raw = True
        if any(n in exif_gps for n in names):
            result.has_gps = True


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------
def _named(text: str | None, names: tuple[str, ...]) -> bool:
    return bool(text) and any(name in text.lower() for name in names)


def _findings(result: XmpResult) -> list[Finding]:
    findings: list[Finding] = []

    # AI label (IPTC digital source type).
    if result.ai_source in SOURCE_TYPES:
        severity, title, detail = SOURCE_TYPES[result.ai_source]
        findings.append(Finding(tool=TOOL, severity=severity, title=title, detail=detail,
                                evidence={"digital_source_type": result.ai_source}))

    # An AI generator named as the creating app.
    tools = [result.creator_tool, *result.history_software]
    ai_tool = next((t for t in tools if _named(t, AI_TOOLS)), None)
    if ai_tool:
        findings.append(Finding(
            tool=TOOL, severity=Severity.HIGH, title=f"Made with an AI image tool: {ai_tool}"[:120],
            detail="The XMP data names an AI image generator as the app that created or saved this file.",
            evidence={"software": ai_tool},
        ))

    # Other files placed or pasted in (Photoshop).
    if result.ancestors_count:
        n = result.ancestors_count
        findings.append(Finding(
            tool=TOOL, severity=Severity.HIGH,
            title=f"Built from {n} other image file{'s' if n != 1 else ''}",
            detail=(
                f"Photoshop recorded {n} other document{'s' if n != 1 else ''} whose content was placed "
                "or pasted into this image (photoshop:DocumentAncestors). The picture is a composite, "
                "though the added part may be as small as a logo or text."
            ),
            evidence={"ancestors_count": n, "first_ids": result.ancestors},
        ))

    # The edit history.
    editors = [s for s in result.history_software if _named(s, EDITORS)]
    saves = [e for e in result.history if e.action in ("saved", "derived", "converted", "edited", "modified")]
    if editors or (saves and result.history_count > 1):
        apps = ", ".join(editors or result.history_software) or "an app"
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title=f"Edit history found: {result.history_count} step{'s' if result.history_count != 1 else ''} in {apps}"[:120],
            detail=(
                "The XMP data keeps a log of saves and conversions (xmpMM:History). Each step shows "
                "when the file was saved, by which app and what changed. Open the metadata details "
                "to read every step."
            ),
            evidence={"steps": result.history_count, "apps": result.history_software},
        ))
    elif result.photoshop_history:
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM, title="Photoshop edit history found",
            detail="Photoshop's own text history of edits is stored in the file (photoshop:History).",
            evidence={"history": result.photoshop_history},
        ))
    elif _named(result.creator_tool, EDITORS):
        findings.append(Finding(
            tool=TOOL, severity=Severity.MEDIUM,
            title=f"XMP says it was made with {result.creator_tool}"[:120],
            detail=(
                "The app that created this file, according to its XMP data, is a photo editor. "
                "That does not prove the content was changed, but it is not straight from a camera."
            ),
            evidence={"creator_tool": result.creator_tool},
        ))

    # Developed from RAW (normal photography, but not camera-original).
    if result.camera_raw:
        findings.append(Finding(
            tool=TOOL, severity=Severity.LOW, title="Developed in Adobe Camera Raw or Lightroom",
            detail=(
                "Camera Raw / Lightroom settings are stored in the file, so its colours and exposure "
                "were adjusted in software. Common for professional photos; not a sign of fakery by itself."
            ),
        ))

    # Saved as a new file from another one.
    if result.derived_from or (
        result.original_document_id and result.document_id and result.original_document_id != result.document_id
    ):
        findings.append(Finding(
            tool=TOOL, severity=Severity.LOW, title="Saved from another file",
            detail=(
                "The XMP data links this file to the document it was first saved from "
                "(xmpMM:DerivedFrom / OriginalDocumentID), so it is an export or copy of another file."
            ),
            evidence={"derived_from": result.derived_from, "original_document_id": result.original_document_id},
        ))

    if result.has_gps:
        findings.append(Finding(
            tool=TOOL, severity=Severity.INFO, title="XMP also stores a GPS position",
            detail="Removing the EXIF location alone would not hide where this photo was taken.",
        ))

    # Always say what was found.
    what = f", created by {result.creator_tool}" if result.creator_tool else ""
    findings.append(Finding(
        tool=TOOL, severity=Severity.INFO, title=f"XMP data found{what}"[:120],
        detail=(
            f"{result.size:,} bytes of XMP (Adobe's extensible metadata)"
            + (", including extended XMP" if result.extended else "")
            + ". It can hold edit history, document IDs, AI labels and more."
        ),
        evidence={"namespaces": result.namespaces},
    ))
    return findings


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_xmp(data: bytes) -> XmpResult:
    """Find and read the XMP packet of an image. Never raises."""
    result = XmpResult()
    try:
        main, extended = _find_packets(data)
    except (struct.error, zlib.error, IndexError, ValueError):
        return result                          # a broken file structure: no XMP
    if not main:
        return result

    result.present = True
    result.extended = extended is not None
    result.size = len(main) + (len(extended) if extended else 0)
    result.packet = _shown(main)

    try:
        roots = [r for r in (_parse(main), _parse(extended) if extended else None) if r is not None]
        for root in roots:
            _read(result, root)
    except Exception:                          # hostile XML must never break the analysis
        roots = []
        result = XmpResult(present=True, extended=result.extended, size=result.size, packet=result.packet)
    if not roots:
        result.findings.append(Finding(
            tool=TOOL, severity=Severity.LOW, title="XMP data is unreadable",
            detail=(
                "The file has an XMP block, but it is broken, too large or uses XML features we refuse "
                "for safety. Damaged metadata can come from a careless editor or from tampering."
            ),
        ))
        return result

    result.readable = True
    result.namespaces = _namespaces(main + (extended or b""))
    seen: list[str] = []
    for event in result.history:
        if event.software and event.software not in seen:
            seen.append(event.software)
    result.history_software = seen[:MAX_LIST]
    result.findings = _findings(result)
    return result
