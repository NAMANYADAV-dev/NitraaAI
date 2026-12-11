"""
test_xmp.py  -  tests for the XMP reader (services/forensics/xmp.py) and
how the metadata tool uses it (services/forensics/metadata.py).

WHAT IT CHECKS:
    1. Where XMP hides: JPEG main packet, JPEG extended XMP (joined by its
       GUID, in offset order), PNG iTXt (plain and compressed), and the
       plain packet inside other formats (WebP, TIFF ...).
    2. Safety: <!DOCTYPE / <!ENTITY refused (no XML bomb), size limits,
       a compressed bomb stays bounded, broken or cut files never raise,
       values cleaned, lists capped, the raw packet cut short.
    3. Every XMP writing style: attributes, child elements,
       rdf:parseType="Resource", nested rdf:Description, Seq/Bag/Alt.
    4. Findings: AI labels, AI tools, pasted-in files, edit history,
       Camera Raw, "saved from another file", GPS, and the INFO summary.
    5. In the metadata tool: XMP read with or without EXIF, "Photoshop"
       not reported twice, and an AI label decides the verdict.
    Run with:   uv run pytest
"""

import io
import random
import struct
import time
import zlib

import pytest
from PIL import Image

from app.schemas.analysis import Verdict
from app.schemas.finding import Severity
from app.services.forensics import xmp as xmp_module
from app.services.forensics.metadata import analyze_metadata
from app.services.forensics.xmp import analyze_xmp
from app.services.scoring import score_findings

NAMESPACES = (
    'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
    'xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/" '
    'xmlns:stEvt="http://ns.adobe.com/xap/1.0/sType/ResourceEvent#" '
    'xmlns:stRef="http://ns.adobe.com/xap/1.0/sType/ResourceRef#" '
    'xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
    'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" '
    'xmlns:exif="http://ns.adobe.com/exif/1.0/" '
    'xmlns:xmpNote="http://ns.adobe.com/xmp/note/" '
    'xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"'
)
PS = "Adobe Photoshop 25.0 (Windows)"


# ------------------------------------------------------------------ helpers --
def packet(attrs: str = "", body: str = "") -> bytes:
    """An XMP packet with one rdf:Description holding `attrs` and `body`."""
    return (
        '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        f'<rdf:Description rdf:about="" {NAMESPACES} {attrs}>{body}</rdf:Description>'
        '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    ).encode("utf-8")


def history(*events: tuple[str, str]) -> str:
    """xmpMM:History from (action, software) pairs, attribute style."""
    items = "".join(
        f'<rdf:li stEvt:action="{action}" stEvt:when="2024-03-01T10:2{n}:00+05:30" stEvt:softwareAgent="{software}"/>'
        for n, (action, software) in enumerate(events)
    )
    return f"<xmpMM:History><rdf:Seq>{items}</rdf:Seq></xmpMM:History>"


def _plain_jpeg(exif: Image.Exif | None = None) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), "blue").save(buffer, "JPEG", **({"exif": exif} if exif is not None else {}))
    return buffer.getvalue()


def jpeg(*segments: bytes, exif: Image.Exif | None = None) -> bytes:
    """A JPEG with extra APP1 segments right after the start marker."""
    data = _plain_jpeg(exif)
    extra = b"".join(b"\xff\xe1" + struct.pack(">H", len(s) + 2) + s for s in segments)
    return data[:2] + extra + data[2:]


def main_segment(xml: bytes) -> bytes:
    return b"http://ns.adobe.com/xap/1.0/\x00" + xml


def extended_segments(xml: bytes, guid: bytes, parts: int = 3) -> list[bytes]:
    """Extended-XMP chunks for `xml`, deliberately in REVERSE order."""
    size = -(-len(xml) // parts)
    chunks = []
    for offset in range(0, len(xml), size):
        chunks.append(
            b"http://ns.adobe.com/xmp/extension/\x00" + guid
            + struct.pack(">II", len(xml), offset) + xml[offset:offset + size]
        )
    return chunks[::-1]


def png(xml: bytes, compressed: bool = False, payload: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(buffer, "PNG")
    data = buffer.getvalue()
    text = payload if payload is not None else (zlib.compress(xml) if compressed else xml)
    body = b"XML:com.adobe.xmp\x00" + (b"\x01" if compressed else b"\x00") + b"\x00" + b"\x00" + b"\x00" + text
    chunk = struct.pack(">I", len(body)) + b"iTXt" + body + struct.pack(">I", zlib.crc32(b"iTXt" + body))
    return data[:33] + chunk + data[33:]              # right after IHDR


def titles(result) -> list[str]:
    return [f.title for f in result.findings]


def severity_of(result, start: str) -> Severity:
    return next(f.severity for f in result.findings if f.title.startswith(start))


FULL = packet(
    f'xmp:CreatorTool="{PS}" xmp:CreateDate="2024-03-01T10:20:00+05:30" '
    'xmp:ModifyDate="2024-03-01T10:22:33+05:30" xmp:MetadataDate="2024-03-01T10:22:33+05:30" '
    'xmpMM:DocumentID="xmp.did:AAA" xmpMM:OriginalDocumentID="xmp.did:BBB" xmpMM:InstanceID="xmp.iid:CCC"',
    history(("created", PS), ("saved", PS), ("saved", PS))
    + '<photoshop:DocumentAncestors><rdf:Bag><rdf:li>xmp.did:P1</rdf:li><rdf:li>xmp.did:P2</rdf:li></rdf:Bag></photoshop:DocumentAncestors>'
    + '<dc:creator><rdf:Seq><rdf:li>Ravi Kumar</rdf:li></rdf:Seq></dc:creator>'
    + '<dc:rights><rdf:Alt><rdf:li xml:lang="x-default">(c) Ravi</rdf:li></rdf:Alt></dc:rights>',
)


# -------------------------------------------------- 1. where XMP is found --
def test_jpeg_main_packet_is_read():
    result = analyze_xmp(jpeg(main_segment(FULL)))
    assert result.present and result.readable and not result.extended
    assert result.creator_tool == PS
    assert result.create_date == "2024-03-01T10:20:00+05:30"
    assert result.modify_date == "2024-03-01T10:22:33+05:30"
    assert result.document_id == "xmp.did:AAA"
    assert result.original_document_id == "xmp.did:BBB"
    assert result.instance_id == "xmp.iid:CCC"
    assert result.history_count == 3
    assert result.ancestors == ["xmp.did:P1", "xmp.did:P2"]
    assert result.creators == ["Ravi Kumar"]
    assert result.rights == "(c) Ravi"
    assert result.size == len(FULL)
    assert result.packet.startswith("<?xpacket")


def test_jpeg_extended_xmp_is_joined_in_order():
    guid = b"0123456789ABCDEF0123456789ABCDEF"
    main = packet(f'xmpNote:HasExtendedXMP="{guid.decode()}" xmp:CreatorTool="Adobe Photoshop 25.0"')
    extended = packet("", history(("created", PS), ("saved", PS)) + (
        '<photoshop:DocumentAncestors><rdf:Bag>'
        + "".join(f"<rdf:li>xmp.did:{n:04d}</rdf:li>" for n in range(40))
        + "</rdf:Bag></photoshop:DocumentAncestors>"
    ))
    result = analyze_xmp(jpeg(main_segment(main), *extended_segments(extended, guid)))
    assert result.extended
    assert result.creator_tool == "Adobe Photoshop 25.0"       # main packet wins
    assert result.history_count == 2                            # from the extension
    assert result.ancestors_count == 40
    assert result.size == len(main) + len(extended)


def test_extended_chunks_with_another_guid_are_ignored():
    main = packet('xmpNote:HasExtendedXMP="0123456789ABCDEF0123456789ABCDEF"')
    other = extended_segments(packet("", history(("saved", PS), ("saved", PS))), b"F" * 32)
    result = analyze_xmp(jpeg(main_segment(main), *other))
    assert not result.extended
    assert result.history_count == 0


def test_extended_chunks_without_a_main_packet_are_ignored():
    chunks = extended_segments(FULL, b"0" * 32)
    assert analyze_xmp(jpeg(*chunks)).present is False


@pytest.mark.parametrize("compressed", [False, True])
def test_png_itxt(compressed):
    result = analyze_xmp(png(FULL, compressed=compressed))
    assert result.readable
    assert result.history_count == 3


def test_png_compressed_bomb_is_bounded(monkeypatch):
    monkeypatch.setattr(xmp_module, "MAX_PACKET", 100_000)
    bomb = zlib.compress(b"<x:xmpmeta " + b"A" * 50_000_000)          # 50 MB that zips small
    started = time.monotonic()
    result = analyze_xmp(png(b"", compressed=True, payload=bomb))
    assert time.monotonic() - started < 2
    assert result.readable is False


@pytest.mark.parametrize("wrapper", [
    lambda xml: b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"\x00" * 20 + b"XMP " + xml + b"junk",
    lambda xml: b"II*\x00" + b"\x00" * 40 + xml + b"\x00" * 10,
    lambda xml: b"GIF89a" + b"\x00" * 10 + b"XMP DataXMP" + xml,
])
def test_plain_packet_in_other_formats(wrapper):
    result = analyze_xmp(wrapper(FULL))
    assert result.readable
    assert result.creator_tool == PS


def test_no_xmp():
    result = analyze_xmp(_plain_jpeg())
    assert result.present is False
    assert result.findings == []


# --------------------------------------------------------------- 2. safety --
@pytest.mark.parametrize("prolog", [
    b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>',
    b'<!DOCTYPE x [<!ENTITY ext SYSTEM "file:///etc/passwd">]>',
    b'<!doctype x>',
    b'<!ENTITY a "b">',
])
def test_doctype_and_entities_are_refused(prolog):
    xml = prolog + b'<x:xmpmeta xmlns:x="adobe:ns:meta/">&b;&ext;</x:xmpmeta>'
    started = time.monotonic()
    result = analyze_xmp(jpeg(main_segment(xml)))
    assert time.monotonic() - started < 1
    assert result.present and not result.readable
    assert titles(result) == ["XMP data is unreadable"]
    assert severity_of(result, "XMP data is unreadable") == Severity.LOW


def test_too_large_packet_is_refused(monkeypatch):
    monkeypatch.setattr(xmp_module, "MAX_PACKET", 1000)
    result = analyze_xmp(jpeg(main_segment(FULL)))
    assert result.present and not result.readable


@pytest.mark.parametrize("xml", [
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><oops></x:xmpmeta>',
    b"<x:xmpmeta xmlns:x='adobe:ns:meta/'><unknown:prefix/></x:xmpmeta>",
    b"<x:xmp",
    b"",
    b"\x00\xff" * 50,
])
def test_broken_xml_is_unreadable_not_a_crash(xml):
    result = analyze_xmp(jpeg(main_segment(xml)))
    assert result.readable is False


@pytest.mark.parametrize("data", [
    b"\xff\xd8\xff\xe1\xff\xff" + b"http://ns.adobe.com/xap/1.0/\x00<x:xmp",
    b"\xff\xd8\xff\xe1\x00\x01",
    b"\xff\xd8\xff",
    b"\x89PNG\r\n\x1a\n\xff\xff\xff\xffiTXt",
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\x16iTXtXML:com.adobe.xmp\x00\x01",
    b"",
])
def test_cut_or_broken_files_never_raise(data):
    analyze_xmp(data)


def test_random_slices_never_raise():
    whole = jpeg(main_segment(FULL), *extended_segments(FULL, b"A" * 32))
    rng = random.Random(7)
    for _ in range(200):
        start = rng.randrange(len(whole))
        piece = bytearray(whole[:start] + whole[start + rng.randrange(1, 50):])
        for _ in range(3):
            piece[rng.randrange(len(piece))] = rng.randrange(256)
        analyze_xmp(bytes(piece))


def test_values_are_cleaned_and_cut():
    long = "x" * 1000
    result = analyze_xmp(jpeg(main_segment(packet(f'xmp:CreatorTool="Evil&#10;&#9;App&#127;{long}"'))))
    assert result.creator_tool.startswith("Evil App")
    assert "\n" not in result.creator_tool and "\x7f" not in result.creator_tool
    assert len(result.creator_tool) <= xmp_module.MAX_VALUE + 3


def test_lists_are_capped_but_counted():
    events = [("saved", PS)] * 120
    ancestors = "".join(f"<rdf:li>id{n}</rdf:li>" for n in range(500))
    xml = packet("", history(*events) + f"<photoshop:DocumentAncestors><rdf:Bag>{ancestors}</rdf:Bag></photoshop:DocumentAncestors>")
    result = analyze_xmp(jpeg(main_segment(xml)))
    assert result.history_count == 120 and len(result.history) == xmp_module.MAX_EVENTS
    assert result.ancestors_count == 500 and len(result.ancestors) == xmp_module.MAX_LIST


def test_raw_packet_is_cut_short(monkeypatch):
    monkeypatch.setattr(xmp_module, "MAX_SHOWN", 200)
    result = analyze_xmp(jpeg(main_segment(FULL)))
    assert result.packet.endswith("(cut short)")
    assert len(result.packet) < 250


# --------------------------------------------------- 3. every writing style --
def test_history_in_every_style():
    body = (
        "<xmpMM:History><rdf:Seq>"
        f'<rdf:li stEvt:action="created" stEvt:softwareAgent="{PS}"/>'
        '<rdf:li rdf:parseType="Resource"><stEvt:action>saved</stEvt:action>'
        f"<stEvt:softwareAgent>{PS}</stEvt:softwareAgent><stEvt:changed>/</stEvt:changed></rdf:li>"
        '<rdf:li><rdf:Description stEvt:action="converted" stEvt:parameters="from image/png to image/jpeg"/></rdf:li>'
        "</rdf:Seq></xmpMM:History>"
    )
    result = analyze_xmp(jpeg(main_segment(packet("", body))))
    assert [(e.action, e.software, e.changed, e.parameters) for e in result.history] == [
        ("created", PS, None, None),
        ("saved", PS, "/", None),
        ("converted", None, None, "from image/png to image/jpeg"),
    ]
    assert result.history_software == [PS]


def test_properties_as_child_elements():
    body = (
        f"<xmp:CreatorTool>{PS}</xmp:CreatorTool>"
        '<xmpMM:DerivedFrom rdf:parseType="Resource"><stRef:documentID>xmp.did:OLD</stRef:documentID></xmpMM:DerivedFrom>'
        "<Iptc4xmpExt:DigitalSourceType>http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia</Iptc4xmpExt:DigitalSourceType>"
        "<dc:description><rdf:Alt><rdf:li xml:lang=\"x-default\">Sunset</rdf:li></rdf:Alt></dc:description>"
    )
    result = analyze_xmp(jpeg(main_segment(packet("", body))))
    assert result.creator_tool == PS
    assert result.derived_from == {"documentID": "xmp.did:OLD"}
    assert result.ai_source == "trainedAlgorithmicMedia"
    assert result.description == "Sunset"


def test_several_descriptions_are_all_read():
    xml = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        f'<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:CreatorTool="{PS}"/>'
        '<rdf:Description rdf:about="" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" crs:Exposure2012="+0.5"/>'
        "</rdf:RDF></x:xmpmeta>"
    ).encode()
    result = analyze_xmp(jpeg(main_segment(xml)))
    assert result.creator_tool == PS
    assert result.camera_raw is True


def test_namespaces_are_listed_with_short_names():
    result = analyze_xmp(jpeg(main_segment(packet('GCamera:MotionPhoto="1"'))))
    assert {"xmp", "photoshop", "crs", "GCamera"} <= set(result.namespaces)
    assert "adobe:ns:meta/" not in result.namespaces


# ------------------------------------------------------------- 4. findings --
@pytest.mark.parametrize("code, severity, title", [
    ("trainedAlgorithmicMedia", Severity.HIGH, "Labelled as made by AI"),
    ("compositeWithTrainedAlgorithmicMedia", Severity.HIGH, "Labelled as edited with AI"),
    ("algorithmicallyEnhanced", Severity.MEDIUM, "Labelled as changed by an algorithm"),
    ("algorithmicMedia", Severity.MEDIUM, "Labelled as computer-generated"),
    ("compositeSynthetic", Severity.MEDIUM, "Labelled as a composite with synthetic parts"),
    ("composite", Severity.MEDIUM, "Labelled as a composite"),
    ("digitalCapture", Severity.INFO, "Labelled as a camera photo"),
])
def test_ai_labels(code, severity, title):
    url = f"http://cv.iptc.org/newscodes/digitalsourcetype/{code}"
    result = analyze_xmp(jpeg(main_segment(packet(f'Iptc4xmpExt:DigitalSourceType="{url}"'))))
    assert result.ai_source == code
    assert title in titles(result)
    assert next(f for f in result.findings if f.title == title).severity == severity


def test_unknown_source_type_gives_no_label():
    url = "http://cv.iptc.org/newscodes/digitalsourcetype/somethingNew"
    result = analyze_xmp(jpeg(main_segment(packet(f'Iptc4xmpExt:DigitalSourceType="{url}"'))))
    assert result.ai_source == "somethingNew"
    assert not any(t.startswith("Labelled") for t in titles(result))


@pytest.mark.parametrize("tool", ["Adobe Firefly", "Midjourney v6", "DALL-E 3", "Stable Diffusion XL"])
def test_ai_tool_as_creator(tool):
    result = analyze_xmp(jpeg(main_segment(packet(f'xmp:CreatorTool="{tool}"'))))
    assert severity_of(result, "Made with an AI image tool") == Severity.HIGH


@pytest.mark.parametrize("count, title", [(1, "Built from 1 other image file"), (3, "Built from 3 other image files")])
def test_pasted_in_files(count, title):
    items = "".join(f"<rdf:li>xmp.did:{n}</rdf:li>" for n in range(count))
    result = analyze_xmp(jpeg(main_segment(packet("", f"<photoshop:DocumentAncestors><rdf:Bag>{items}</rdf:Bag></photoshop:DocumentAncestors>"))))
    assert title in titles(result)
    assert severity_of(result, "Built from") == Severity.HIGH


def test_editor_history_is_medium():
    result = analyze_xmp(jpeg(main_segment(packet("", history(("created", PS), ("saved", PS))))))
    finding = next(f for f in result.findings if f.title.startswith("Edit history found"))
    assert finding.severity == Severity.MEDIUM
    assert finding.title == f"Edit history found: 2 steps in {PS}"


def test_several_saves_by_any_app_count_as_history():
    result = analyze_xmp(jpeg(main_segment(packet("", history(("created", "Some App"), ("saved", "Some App"))))))
    assert severity_of(result, "Edit history found") == Severity.MEDIUM


def test_a_single_camera_created_event_is_not_an_edit():
    result = analyze_xmp(jpeg(main_segment(packet("", history(("created", "Pixel Camera"))))))
    assert not any(t.startswith("Edit history") for t in titles(result))


def test_photoshop_text_history():
    result = analyze_xmp(jpeg(main_segment(packet('photoshop:History="Levels, Crop, Healing Brush"'))))
    assert severity_of(result, "Photoshop edit history found") == Severity.MEDIUM


def test_editor_as_creator_tool_only():
    result = analyze_xmp(jpeg(main_segment(packet('xmp:CreatorTool="GIMP 2.10"'))))
    assert severity_of(result, "XMP says it was made with GIMP 2.10") == Severity.MEDIUM


def test_camera_app_as_creator_is_only_info():
    result = analyze_xmp(jpeg(main_segment(packet('xmp:CreatorTool="Pixel 8 Pro HDR+"'))))
    assert {f.severity for f in result.findings} == {Severity.INFO}


def test_camera_raw_is_low():
    result = analyze_xmp(jpeg(main_segment(packet('crs:Exposure2012="+0.50"'))))
    assert severity_of(result, "Developed in Adobe Camera Raw") == Severity.LOW


@pytest.mark.parametrize("attrs, expected", [
    ('xmpMM:DocumentID="a" xmpMM:OriginalDocumentID="b"', True),
    ('xmpMM:DocumentID="a" xmpMM:OriginalDocumentID="a"', False),
    ('xmpMM:DocumentID="a"', False),
])
def test_saved_from_another_file(attrs, expected):
    result = analyze_xmp(jpeg(main_segment(packet(attrs))))
    assert ("Saved from another file" in titles(result)) is expected


def test_gps_in_xmp_is_mentioned():
    result = analyze_xmp(jpeg(main_segment(packet('exif:GPSLatitude="31,37.2N" exif:GPSLongitude="74,52.5E"'))))
    assert result.has_gps
    assert severity_of(result, "XMP also stores a GPS position") == Severity.INFO


def test_summary_is_always_last_and_info():
    result = analyze_xmp(jpeg(main_segment(FULL)))
    last = result.findings[-1]
    assert last.title == f"XMP data found, created by {PS}"
    assert last.severity == Severity.INFO
    assert all(f.tool == "metadata" for f in result.findings)


# ------------------------------------------------- 5. in the metadata tool --
def _exif(software: str | None = None) -> Image.Exif:
    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "EOS R5"
    if software:
        exif[0x0131] = software
    return exif


def test_xmp_is_read_even_without_exif():
    result = analyze_metadata(jpeg(main_segment(FULL)))
    assert result.has_exif is False
    assert result.xmp.history_count == 3
    assert "No camera metadata found" in titles(result)
    assert "Built from 2 other image files" in titles(result)


def test_xmp_with_exif():
    result = analyze_metadata(jpeg(main_segment(FULL), exif=_exif("EOS R5 Firmware 1.0")))
    assert result.has_exif and result.xmp.readable
    assert any(t.startswith("Edit history found") for t in titles(result))


def test_photoshop_is_not_reported_twice():
    xml = packet('xmp:CreatorTool="Adobe Photoshop 25.0"')
    result = analyze_metadata(jpeg(main_segment(xml), exif=_exif("Adobe Photoshop 25.0")))
    assert "Saved by editing software: Adobe Photoshop 25.0" in titles(result)
    assert not any(t.startswith("XMP says it was made with") for t in titles(result))


def test_xmp_editor_is_kept_when_exif_names_no_editor():
    xml = packet('xmp:CreatorTool="Adobe Photoshop 25.0"')
    result = analyze_metadata(jpeg(main_segment(xml), exif=_exif("EOS R5 Firmware 1.0")))
    assert "XMP says it was made with Adobe Photoshop 25.0" in titles(result)


def test_history_is_kept_even_when_exif_names_the_editor():
    result = analyze_metadata(jpeg(main_segment(FULL), exif=_exif(PS)))
    assert any(t.startswith("Edit history found") for t in titles(result))


def test_ai_label_makes_the_verdict_manipulated():
    url = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
    result = analyze_metadata(jpeg(main_segment(packet(f'Iptc4xmpExt:DigitalSourceType="{url}"'))))
    score = score_findings(result.findings)
    assert score.verdict == Verdict.MANIPULATED
    assert "Labelled as made by AI" in score.reasons


def test_no_xmp_changes_nothing():
    result = analyze_metadata(jpeg(exif=_exif("EOS R5 Firmware 1.0")))
    assert result.xmp.present is False
    assert not any("XMP" in t for t in titles(result))
