"""
test_iptc_icc.py  -  IPTC block and ICC colour profile
(services/forensics/iptc_icc.py, and how metadata.py uses them).

HOW THE TEST FILES ARE MADE:
    IPTC: a JPEG with a hand-built APP13 "Photoshop 3.0" segment holding an
          8BIM 0x0404 resource with IPTC datasets (1C 02 <n> <len> <text>).
    ICC:  a real profile from Pillow's colour engine (v4, 'mluc' text), and
          hand-built v2 profiles ('desc' / 'text' tags) to control the names
          and to test broken offsets.

WHAT IT CHECKS:
    1. IPTC fields, repeated keywords/authors, date + time zone, UTF-8 and
       Latin-1 text, the INFO and editor (LOW) findings.
    2. ICC header and texts (v2 and v4), editor names, broken profiles.
    3. Files without either block, junk, and hostile sizes and offsets.
    4. metadata.py: both are in the result, and an editor already named by
       EXIF is not counted again.
    Run with:   uv run pytest
"""

import io
import struct

import pytest
from PIL import Image, ImageCms

from app.schemas.finding import Severity
from app.services.forensics import iptc_icc
from app.services.forensics.iptc_icc import analyze_icc, analyze_iptc
from app.services.forensics.metadata import analyze_metadata


# ----------------------------------------------------------------- helpers --
def iptc_block(datasets: list[tuple[int, int, bytes]]) -> bytes:
    """IPTC datasets -> one 8BIM 0x0404 resource -> an APP13 segment."""
    body = b"".join(b"\x1c" + bytes([record, number]) + struct.pack(">H", len(value)) + value
                    for record, number, value in datasets)
    if len(body) % 2:
        body += b"\x00"
    resource = b"8BIM" + b"\x04\x04" + b"\x00\x00" + struct.pack(">I", len(body)) + body
    payload = b"Photoshop 3.0\x00" + resource
    return b"\xff\xed" + struct.pack(">H", len(payload) + 2) + payload


def jpeg(app13: bytes = b"", icc: bytes | None = None, exif: bytes | None = None, size=(64, 48)) -> bytes:
    buffer = io.BytesIO()
    options = {}
    if icc:
        options["icc_profile"] = icc
    if exif:
        options["exif"] = exif
    Image.new("RGB", size, (200, 100, 50)).save(buffer, "JPEG", **options)
    data = buffer.getvalue()
    return data[:2] + app13 + data[2:]          # APP13 right after SOI


def icc_v2(desc: str = "Test RGB", cprt: str = "Public", creator=b"ADBE", cmm=b"Lino",
           device_class=b"mntr", desc_offset: int | None = None) -> bytes:
    """A minimal v2 profile: header + tag table with 'desc' and 'cprt'."""
    desc_tag = b"desc" + b"\x00" * 4 + struct.pack(">I", len(desc) + 1) + desc.encode("latin-1") + b"\x00"
    desc_tag += b"\x00" * ((4 - len(desc_tag) % 4) % 4)
    cprt_tag = b"text" + b"\x00" * 4 + cprt.encode("latin-1") + b"\x00"
    cprt_tag += b"\x00" * ((4 - len(cprt_tag) % 4) % 4)
    table_start = 128
    data_start = table_start + 4 + 2 * 12
    d_off = desc_offset if desc_offset is not None else data_start
    c_off = data_start + len(desc_tag)
    table = struct.pack(">I", 2) + struct.pack(">4sII", b"desc", d_off, len(desc_tag)) \
        + struct.pack(">4sII", b"cprt", c_off, len(cprt_tag))
    total = data_start + len(desc_tag) + len(cprt_tag)
    header = struct.pack(">I", total) + cmm + bytes([2, 0x10, 0, 0]) + device_class + b"RGB " + b"XYZ " \
        + struct.pack(">6H", 2019, 5, 6, 7, 8, 9) + b"acsp" + b"APPL" + b"\x00" * 4 \
        + b"appl" + b"\x00" * 4 + b"\x00" * 8 + b"\x00" * 4 + b"\x00" * 12 + creator + b"\x00" * 44
    assert len(header) == 128
    return header + table + desc_tag + cprt_tag


# ----------------------------------------------------------------- 1. IPTC --
NEWS = [
    (2, 5, b"Market day"),
    (2, 120, b"Stalls at the old market"),
    (2, 25, b"market"),
    (2, 25, b"food"),
    (2, 25, b"Amritsar"),
    (2, 80, b"A. Singh"),
    (2, 80, b"B. Kaur"),
    (2, 110, b"Example News"),
    (2, 116, b"Example News 2024"),
    (2, 55, b"20240301"),
    (2, 60, b"102000+0530"),
    (2, 90, b"Amritsar"),
    (2, 101, b"India"),
]


def test_iptc_fields():
    result = analyze_iptc(jpeg(iptc_block(NEWS)))
    assert result.present
    assert result.keywords == ["market", "food", "Amritsar"]
    assert result.authors == ["A. Singh", "B. Kaur"]
    assert result.copyright == "Example News 2024"
    assert result.fields["Title"] == "Market day"
    assert result.fields["Caption"] == "Stalls at the old market"
    assert result.fields["Keywords"] == "market, food, Amritsar"
    assert result.fields["Date created"] == "2024-03-01 10:20:00 +05:30"
    assert result.fields["City"] == "Amritsar" and result.fields["Country"] == "India"
    assert "Time created" not in result.fields              # shown inside the date
    assert list(result.fields)[0] == "Title"                 # fixed order, not file order


def test_iptc_info_finding():
    findings = analyze_iptc(jpeg(iptc_block(NEWS))).findings
    assert len(findings) == 1
    assert findings[0].severity == Severity.INFO
    assert findings[0].title == "IPTC data found, by A. Singh, B. Kaur; © Example News 2024"


def test_iptc_without_people():
    findings = analyze_iptc(jpeg(iptc_block([(2, 120, b"Just a caption")]))).findings
    assert findings[0].title == "IPTC data found"


@pytest.mark.parametrize("program, flagged", [
    (b"Adobe Photoshop", True),
    (b"GIMP", True),
    (b"Canon EOS Utility", False),
])
def test_iptc_program(program, flagged):
    result = analyze_iptc(jpeg(iptc_block([(2, 65, program), (2, 70, b"2.10")])))
    assert result.program == f"{program.decode()} 2.10"
    assert result.fields["Program"] == result.program
    low = [f for f in result.findings if f.severity == Severity.LOW]
    assert bool(low) is flagged
    if flagged:
        assert low[0].title == f"IPTC says it was made with {program.decode()} 2.10"


def test_iptc_text_encodings():
    result = analyze_iptc(jpeg(iptc_block([
        (1, 90, b"\x1b%G"),
        (2, 120, "हरमंदिर साहिब".encode("utf-8")),
        (2, 80, "José".encode("latin-1")),          # old Latin-1 file
        (2, 5, b"bad\x07control\x00chars"),
    ])))
    assert result.fields["Caption"] == "हरमंदिर साहिब"
    assert result.authors == ["José"]
    assert result.fields["Title"] == "badcontrolchars"


def test_iptc_limits():
    many = [(2, 25, f"kw{i}".encode()) for i in range(50)] + [(2, 120, b"x" * 1000)]
    result = analyze_iptc(jpeg(iptc_block(many)))
    assert len(result.keywords) == iptc_icc.MAX_LIST
    assert len(result.fields["Caption"]) == iptc_icc.MAX_VALUE


@pytest.mark.parametrize("date, time, expected", [
    ("20240301", None, "2024-03-01"),
    ("20240301", "102000", "2024-03-01 10:20:00"),
    ("2024031", None, None),
    ("yyyymmdd", None, None),
])
def test_iptc_dates(date, time, expected):
    assert iptc_icc._iptc_date(date, time) == expected


# ------------------------------------------------------------------ 2. ICC --
def test_icc_from_the_colour_engine():
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    result = analyze_icc(jpeg(icc=profile))
    assert result.present and result.readable
    assert result.description == "sRGB built-in"            # v4 'mluc' text
    assert result.made_by == "Little CMS"
    assert result.version.startswith("4.")
    assert result.device_class == "Display"
    assert result.color_space == "RGB"
    assert [f.title for f in result.findings] == ["Colour profile: sRGB built-in"]


def test_icc_v2_header_and_texts():
    result = analyze_icc(jpeg(icc=icc_v2(desc="Display P3", cprt="Copyright Apple Inc., 2019", creator=b"appl")))
    assert result.description == "Display P3"
    assert result.copyright == "Copyright Apple Inc., 2019"
    assert result.made_by == "Apple"
    assert result.cmm == "Linotype"
    assert result.version == "2.1"
    assert result.created == "2019-05-06 07:08:09"
    assert result.device_maker == "Apple"
    assert result.findings[0].title == "Colour profile: Display P3"
    assert "made by Apple" in result.findings[0].detail


@pytest.mark.parametrize("desc, cprt, editor", [
    ("GIMP built-in sRGB", "Public Domain", "Gimp"),
    ("sRGB", "Exported by Adobe Photoshop", "Photoshop"),
    ("Adobe RGB (1998)", "Copyright 1999 Adobe Systems Incorporated", None),   # cameras use it too
    ("sRGB IEC61966-2.1", "Copyright (c) 1998 Hewlett-Packard Company", None),
])
def test_icc_editor_names(desc, cprt, editor):
    findings = analyze_icc(jpeg(icc=icc_v2(desc=desc, cprt=cprt))).findings
    low = [f for f in findings if f.severity == Severity.LOW]
    if editor:
        assert low and low[0].title == f"Colour profile made by {editor}"
    else:
        assert low == []


@pytest.mark.parametrize("make_profile", [
    lambda: b"not a profile at all, just text" * 10,                          # no 'acsp'
    lambda: icc_v2()[:100],                                                    # cut short
    lambda: icc_v2(desc_offset=10_000),                                        # offset outside
    lambda: icc_v2()[:128] + struct.pack(">I", 10**9) + icc_v2()[132:],        # huge tag count
])
def test_broken_profiles_never_crash(make_profile):
    result = analyze_icc(jpeg(icc=make_profile()))
    assert result.present
    titles = [f.title for f in result.findings]
    assert titles == ["Colour profile is unreadable"] or titles[0].startswith("Colour profile: ")


def test_bad_desc_offset_keeps_the_header():
    result = analyze_icc(jpeg(icc=icc_v2(desc_offset=10_000)))
    assert result.readable and result.description is None
    assert result.made_by == "Adobe"
    assert result.findings[0].title == "Colour profile: unnamed"


def test_too_big_profile_is_not_read(monkeypatch):
    monkeypatch.setattr(iptc_icc, "MAX_BLOCK", 100)
    result = analyze_icc(jpeg(icc=icc_v2()))
    assert result.present and not result.readable
    assert result.findings[0].title == "Colour profile is unreadable"


# -------------------------------------------------------- 3. none or junk --
@pytest.mark.parametrize("data", [jpeg(), b"", b"junk" * 100])
def test_nothing_found(data):
    assert analyze_iptc(data).present is False and analyze_iptc(data).findings == []
    assert analyze_icc(data).present is False and analyze_icc(data).findings == []


def test_png_icc():
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buffer, "PNG", icc_profile=icc_v2(desc="PNG profile"))
    assert analyze_icc(buffer.getvalue()).description == "PNG profile"


# -------------------------------------------------------- 4. metadata.py --
def exif_with_software(name: str) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "EOS 80D"
    exif[0x0131] = name
    return exif.tobytes()


def test_metadata_carries_both():
    result = analyze_metadata(jpeg(iptc_block(NEWS), icc=icc_v2(desc="Display P3", creator=b"appl")))
    assert result.iptc.present and result.icc.description == "Display P3"
    titles = [f.title for f in result.findings]
    assert "Colour profile: Display P3" in titles
    assert any(t.startswith("IPTC data found") for t in titles)


def test_editor_counted_once():
    data = jpeg(iptc_block([(2, 65, b"Adobe Photoshop")]), icc=icc_v2(desc="GIMP built-in sRGB"),
                exif=exif_with_software("GIMP 2.10"))
    titles = [f.title for f in analyze_metadata(data).findings]
    assert any(t.startswith("Saved by editing software") for t in titles)
    assert "Colour profile made by Gimp" not in titles
    assert not any(t.startswith("IPTC says it was made with") for t in titles)
    assert "Colour profile: GIMP built-in sRGB" in titles      # the INFO stays


def test_editor_reported_when_nothing_else_named_it():
    data = jpeg(icc=icc_v2(desc="GIMP built-in sRGB"), exif=exif_with_software("Camera firmware 1.0"))
    titles = [f.title for f in analyze_metadata(data).findings]
    assert "Colour profile made by Gimp" in titles


def test_whole_analysis(client):
    data = jpeg(iptc_block(NEWS), icc=icc_v2(desc="Display P3"))
    response = client.post("/api/analyze", files={"file": ("news.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    metadata = response.json()["metadata"]
    assert metadata["iptc"]["fields"]["City"] == "Amritsar"
    assert metadata["icc"]["description"] == "Display P3"
