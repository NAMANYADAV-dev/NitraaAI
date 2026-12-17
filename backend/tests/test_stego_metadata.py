"""
test_stego_metadata.py  -  tests for steganography engine 6, Metadata (stego_metadata.py).

WHAT IT CHECKS:
    1. Each hiding trick is found, in each place:
         base64 / hex blocks in EXIF, XMP, IPTC-free JPEG comment, PNG tEXt / zTXt / iTXt;
         random-looking text (Ascii85); text after the zero byte; oversize fields;
         encrypted-looking binary EXIF tags.
    2. Severity: decoded program code / file -> HIGH; other blocks -> MEDIUM;
       oversize alone -> LOW; a clean file -> one INFO finding.
    3. No false alarms on data apps store on purpose: Google depth maps
       (base64 pictures in XMP), ImageMagick "Raw profile type" hex, Apple
       binary plists, Windows zero padding, short IDs / hashes, normal
       captions, AI-generator JSON in PNG text.
    4. No double counting: base64 of 200+ characters that decodes to a file
       or script is left to payload_scan.py ("already reported", INFO).
    5. Safety: broken files and huge compressed PNG text never crash it.

    Run with:   .venv/Scripts/python.exe -m pytest tests/test_stego_metadata.py
"""

import base64
import io
import json
import os
import struct
import zipfile
import zlib

import numpy as np
import pytest
from PIL import Image, PngImagePlugin

from app.schemas.finding import Severity
from app.services.forensics.stego_metadata import (
    TOOL,
    analyze_stego_metadata,
    char_entropy,
    check_value,
)

SECRET = bytes(np.random.default_rng(7).integers(0, 256, 300, dtype=np.uint8))   # encrypted-looking
PHP = b"<?php system($_GET['c']); ?> and some more words so the block is long enough"


# ----------------------------------------------------------------- helpers --
def _image() -> Image.Image:
    rng = np.random.default_rng(1)
    return Image.fromarray(np.clip(rng.normal(128, 30, (48, 64, 3)), 0, 255).astype(np.uint8))


def jpeg(**kwargs) -> bytes:
    buffer = io.BytesIO()
    _image().save(buffer, "JPEG", **kwargs)
    return buffer.getvalue()


def jpeg_exif(tags: dict) -> bytes:
    exif = Image.Exif()
    for tag, value in tags.items():
        exif[tag] = value
    return jpeg(exif=exif.tobytes())


def png(texts: list[tuple[str, str, bool]] = (), itxt: list[tuple[str, str, bool]] = ()) -> bytes:
    info = PngImagePlugin.PngInfo()
    for key, value, compressed in texts:
        info.add_text(key, value, zip=compressed)
    for key, value, compressed in itxt:
        info.add_itxt(key, value, zip=compressed)
    buffer = io.BytesIO()
    _image().save(buffer, "PNG", pnginfo=info)
    return buffer.getvalue()


def xmp_jpeg(attribute: str, value: str) -> bytes:
    packet = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
              '<rdf:Description xmlns:GDepth="http://ns.google.com/photos/1.0/depthmap/" '
              'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/" '
              f'xmpMM:DocumentID="xmp.did:0123456789abcdef0123456789abcdef" {attribute}="{value}"/>'
              '</rdf:RDF></x:xmpmeta>')
    return jpeg(xmp=packet.encode())


def top(data: bytes):
    """The engine's strongest finding."""
    findings = analyze_stego_metadata(data).findings
    assert findings and all(f.tool == TOOL for f in findings)
    return max(findings, key=lambda f: list(Severity).index(f.severity))


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


# -------------------------------------------------------- 1. clean files --
def test_clean_jpeg_without_metadata_is_info():
    result = analyze_stego_metadata(jpeg())
    assert result.fields_checked == 0 and result.hits == []
    assert [f.severity for f in result.findings] == [Severity.INFO]
    assert result.findings[0].title == "No metadata to look into"


def test_normal_camera_exif_is_info():
    data = jpeg_exif({0x010F: "Canon", 0x0110: "Canon EOS R6", 0x0131: "Adobe Photoshop 25.0 (Windows)",
                      0x0132: "2026:12:01 10:22:33", 0x010E: "Sunset over the old harbour, taken from the pier."})
    result = analyze_stego_metadata(data)
    assert result.fields_checked >= 5 and "EXIF" in result.sources
    assert top(data).severity == Severity.INFO
    assert top(data).title == "Nothing hidden inside the metadata fields"


def test_trailing_zero_padding_is_not_text_after_nul():
    assert check_value("EXIF", "Make", "NIKON CORPORATION\x00\x00\x00\x00") == []
    assert check_value("EXIF", "Make", "Canon\x00   ") == []


# ------------------------------------------------- 2. encoded blocks found --
def test_base64_secret_in_exif_is_medium():
    finding = top(jpeg_exif({0x010E: b64(SECRET)}))
    assert finding.severity == Severity.MEDIUM
    assert "EXIF ImageDescription" in finding.title
    hit = finding.evidence["hits"][0]
    # 300 random bytes read ~7.3 bits/byte: below the 7.5 "encrypted" line
    # (short pieces read low), so describe() calls them binary data.
    assert hit["issue"] == "base64 block" and hit["decoded"]["kind"] == "binary data"
    big = check_value("EXIF", "ImageDescription", b64(os.urandom(4096)))
    assert big[0].decoded.kind == "encrypted or compressed data" and big[0].severity == Severity.MEDIUM


def test_hex_secret_in_exif_is_medium():
    finding = top(jpeg_exif({0x0131: SECRET.hex()}))
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence["hits"][0]["issue"] == "hex block"


def test_upper_case_hex_is_found_too():
    hits = check_value("EXIF", "Artist", SECRET.hex().upper())
    assert [h.issue for h in hits] == ["hex block"]


def test_short_php_in_base64_is_high():
    # 100-199 characters: below payload_scan's line, so this engine scores it.
    block = b64(PHP)
    assert 100 <= len(block) < 200
    finding = top(jpeg_exif({0x010E: block}))
    assert finding.severity == Severity.HIGH
    assert finding.title.startswith("Program code hidden in EXIF ImageDescription")


def test_small_zip_in_hex_is_high():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("secret.txt", "meet at the bridge at nine")
    hits = check_value("PNG text", "Comment", buffer.getvalue().hex())
    assert hits and hits[0].severity == Severity.HIGH
    assert hits[0].decoded.kind.startswith("ZIP archive")


def test_long_base64_file_is_left_to_payload_scan():
    long_php = PHP * 4
    assert len(b64(long_php)) >= 200
    hits = check_value("EXIF", "ImageDescription", b64(long_php))
    assert hits and hits[0].already_reported and hits[0].severity == Severity.INFO
    assert top(jpeg_exif({0x010E: b64(long_php)})).severity == Severity.INFO


def test_base64_in_jpeg_comment():
    finding = top(jpeg(comment=b64(SECRET).encode()))
    assert finding.severity == Severity.MEDIUM and "JPEG comment" in finding.title


@pytest.mark.parametrize("compressed", [False, True])
def test_base64_in_png_text_and_ztxt(compressed):
    finding = top(png(texts=[("Comment", b64(SECRET), compressed)]))
    assert finding.severity == Severity.MEDIUM and "PNG text Comment" in finding.title


@pytest.mark.parametrize("compressed", [False, True])
def test_hex_in_png_itxt(compressed):
    finding = top(png(itxt=[("Description", SECRET.hex(), compressed)]))
    assert finding.severity == Severity.MEDIUM


def test_base64_in_xmp_property():
    finding = top(xmp_jpeg("dc:secretNote", b64(SECRET)))
    assert finding.severity == Severity.MEDIUM and "XMP dc:secretNote" in finding.title


def test_xmp_line_breaks_inside_base64_are_joined():
    wrapped = "&#xA;".join(b64(SECRET)[i:i + 76] for i in range(0, len(b64(SECRET)), 76))
    assert top(xmp_jpeg("dc:secretNote", wrapped)).severity == Severity.MEDIUM


def test_url_safe_base64_is_decoded():
    block = base64.urlsafe_b64encode(SECRET).decode()
    assert "-" in block or "_" in block
    hits = check_value("XMP", "dc:note", block)
    assert hits and hits[0].issue == "base64 block" and hits[0].decoded is not None


# ------------------------------------------------- 3. other hiding tricks --
def test_text_after_nul_in_exif_make():
    finding = top(jpeg_exif({0x010F: "Canon\x00my secret password is 1234"}))
    assert finding.severity == Severity.MEDIUM and finding.title == "Hidden data in EXIF Make"
    assert finding.evidence["hits"][0]["issue"] == "text after NUL"
    assert "secret password" in finding.evidence["hits"][0]["preview"]


def test_random_text_ascii85_is_medium():
    finding = top(png(texts=[("Comment", base64.a85encode(SECRET).decode(), False)]))
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence["hits"][0]["issue"] == "random text"


def test_oversize_field_alone_is_low():
    finding = top(jpeg_exif({0x010E: "word " * 400}))
    assert finding.severity == Severity.LOW
    assert finding.title == "Unusually large metadata field: EXIF ImageDescription"


def test_encrypted_binary_exif_tag_is_medium():
    hits = check_value("EXIF", "tag 0xABCD", os.urandom(1024))
    assert [(h.issue, h.severity) for h in hits] == [("binary data", Severity.MEDIUM)]


def test_several_fields_are_counted_in_one_finding():
    data = jpeg_exif({0x010E: b64(SECRET), 0x0131: SECRET.hex(), 0x013B: b64(SECRET[::-1])})
    medium = [f for f in analyze_stego_metadata(data).findings if f.severity == Severity.MEDIUM]
    assert len(medium) == 1 and "2 more fields hold hidden data too." in medium[0].detail


# --------------------------------------------- 4. normal data stays quiet --
def test_google_depth_map_picture_in_xmp_is_known():
    result = analyze_stego_metadata(xmp_jpeg("GDepth:Data", b64(jpeg())))
    assert result.findings[0].severity == Severity.INFO
    assert result.hits and all(h.known for h in result.hits)
    assert "XMP GDepth:Data" in result.findings[0].detail


def test_any_base64_picture_is_normal_even_in_other_fields():
    hits = check_value("XMP", "dc:thumb", b64(png()))
    assert hits and hits[0].known and hits[0].severity == Severity.INFO


def test_apple_binary_plist_is_normal():
    plist = b"bplist00" + SECRET
    hits = check_value("XMP", "apple_desktop:solar", b64(plist))
    assert hits and hits[0].known


def test_imagemagick_raw_profile_is_normal():
    profile = "\nexif\n     300\n" + "\n".join(SECRET.hex()[i:i + 72] for i in range(0, 600, 72))
    assert top(png(texts=[("Raw profile type exif", profile, True)])).severity == Severity.INFO


def test_windows_zero_padding_and_small_binary_tags_are_ignored():
    assert check_value("EXIF", "tag 0xEA1C", b"\x00" * 2060) == []
    assert check_value("EXIF", "ComponentsConfiguration", b"\x01\x02\x03\x00") == []


def test_ids_and_hashes_are_below_the_line():
    for value in ("0123456789abcdef0123456789abcdef",                      # 32-hex document ID
                  "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",   # SHA-256
                  b64(os.urandom(64))):                                       # 88-char signature
        assert check_value("XMP", "xmpMM:DocumentID", value) == []


def test_digits_and_paths_are_not_encoded_blocks():
    assert check_value("XMP", "crs:numbers", "1234567890" * 15) == []
    assert check_value("EXIF", "DocumentName", "/home/user/pictures/holiday/" * 5) == []


def test_ai_generator_text_and_json_are_normal():
    workflow = json.dumps({str(i): {"inputs": {"seed": 123456789 + i, "steps": 20, "cfg": 7.5,
                                               "sampler_name": "euler", "model": ["4", 0]},
                                    "class_type": "KSampler"} for i in range(200)}, separators=(",", ":"))
    parameters = ("a cat on a sofa, masterpiece\nNegative prompt: blurry\nSteps: 20, Sampler: Euler a, "
                  "CFG scale: 7, Seed: 1234, Size: 512x512, Model hash: 6ce0161689")
    data = png(texts=[("prompt", workflow, False), ("parameters", parameters, False)])
    assert top(data).severity == Severity.INFO


def test_long_normal_caption_is_not_random_text():
    caption = ("The old lighthouse at the end of the harbour wall, photographed at dusk while the fishing "
               "boats came back in and the gulls followed them home over the water.")
    assert check_value("IPTC", "2:120", caption) == []
    assert char_entropy(caption) < 5.5 < char_entropy(base64.a85encode(SECRET).decode())


# ------------------------------------------------------------- 5. safety --
def test_broken_files_never_crash():
    for data in (b"", b"not an image", jpeg()[:40], png()[:30], b"\xff\xd8\xff\xfe\x00\x01",
                 b"\x89PNG\r\n\x1a\n" + b"\xff" * 20):
        result = analyze_stego_metadata(data)
        assert result.findings and result.findings[0].severity == Severity.INFO


def test_huge_compressed_png_text_is_capped():
    bomb = zlib.compress(b"A" * (50 * 1024 * 1024))          # 50 MB of text, ~50 KB compressed
    body = b"Comment\x00\x00" + bomb
    chunk = struct.pack(">I", len(body)) + b"zTXt" + body + struct.pack(">I", zlib.crc32(b"zTXt" + body))
    data = png()
    data = data[:33] + chunk + data[33:]                     # right after IHDR
    result = analyze_stego_metadata(data)
    assert result.fields_checked == 1
    oversize = [h for h in result.hits if h.issue == "oversize field"]
    assert oversize and oversize[0].size <= 1024 * 1024
