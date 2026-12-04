"""
file_structure.py  -  Metadata upgrade: the "File" group (like exiftool's).

WHAT IT DOES:
    `analyze_file_structure(data, mime_type)` reads the image's own header
    (not the EXIF block) and returns how the picture itself is stored:

        JPEG:  Encoding Process     e.g. "Baseline DCT, Huffman coding"
               Bits Per Sample      e.g. 8
               Color Components     e.g. 3 (Y, Cb, Cr)
               YCbCr Sub Sampling   e.g. "YCbCr4:2:0 (2 2)"
               Image Width / Height (from the header itself)
        PNG:   Bit Depth, Color Type, Compression, Filter, Interlace
               (from the IHDR chunk)

    These are the same facts exiftool lists under "File", computed here in
    plain Python, so they work everywhere without installing exiftool.

WHY IT MATTERS FOR FORENSICS:
    - Phones almost always save "Baseline" JPEGs with 4:2:0 colour
      sub-sampling. Editors and websites often save "Progressive" JPEGs or
      use 4:4:4. A mismatch with the claimed camera is a hint that the file
      was re-saved by something else.
    - The header's width/height should match EXIF's "Exif Image Width /
      Height". If they differ, the picture was resized or cropped after the
      camera wrote its EXIF.

HOW A JPEG HEADER WORKS (short):
    A JPEG is a chain of blocks, each starting with FF and a marker byte.
    The "Start Of Frame" block (FF C0 ... FF CF) describes the picture:
        [precision 1 byte][height 2][width 2][components 1]
        then per component: [id 1][sampling factors 1][table 1]
    Which SOF marker it is tells the encoding process (baseline,
    progressive, lossless ...).
"""

import struct

from pydantic import BaseModel

# Start-Of-Frame marker -> encoding process name (as exiftool words it).
SOF_PROCESS = {
    0xC0: "Baseline DCT, Huffman coding",
    0xC1: "Extended sequential DCT, Huffman coding",
    0xC2: "Progressive DCT, Huffman coding",
    0xC3: "Lossless, Huffman coding",
    0xC5: "Sequential DCT, differential Huffman coding",
    0xC6: "Progressive DCT, differential Huffman coding",
    0xC7: "Lossless, differential Huffman coding",
    0xC9: "Extended sequential DCT, arithmetic coding",
    0xCA: "Progressive DCT, arithmetic coding",
    0xCB: "Lossless, arithmetic coding",
    0xCD: "Sequential DCT, differential arithmetic coding",
    0xCE: "Progressive DCT, differential arithmetic coding",
    0xCF: "Lossless, differential arithmetic coding",
}

# Colour sub-sampling, from the first (Y) component's sampling factors
# (horizontal, vertical) when the colour components use 1x1.
SUBSAMPLING_NAMES = {
    (1, 1): "YCbCr4:4:4 (1 1)",
    (2, 1): "YCbCr4:2:2 (2 1)",
    (2, 2): "YCbCr4:2:0 (2 2)",
    (4, 1): "YCbCr4:1:1 (4 1)",
    (1, 2): "YCbCr4:4:0 (1 2)",
    (4, 2): "YCbCr4:1:0 (4 2)",
}

PNG_COLOR_TYPES = {
    0: "Grayscale",
    2: "RGB",
    3: "Palette",
    4: "Grayscale with Alpha",
    6: "RGB with Alpha",
}


class FileStructureResult(BaseModel):
    """How the image itself is stored. Fields that do not apply stay None."""

    format: str | None = None             # "JPEG" or "PNG" (None = not read)
    image_width: int | None = None
    image_height: int | None = None
    # JPEG
    encoding_process: str | None = None
    progressive: bool | None = None
    bits_per_sample: int | None = None
    color_components: int | None = None
    ycbcr_subsampling: str | None = None
    # PNG
    bit_depth: int | None = None
    color_type: str | None = None
    interlaced: bool | None = None


def _read_jpeg(data: bytes, result: FileStructureResult) -> None:
    """Walk the JPEG blocks until the first Start-Of-Frame block."""
    pos, size = 2, len(data)  # skip FF D8 (start of image)
    while pos + 4 <= size:
        if data[pos] != 0xFF:
            return
        marker = data[pos + 1]
        if marker == 0xFF:  # padding
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker in (0xD9, 0xDA):  # end of image / start of scan: no SOF found
            return
        length = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
        if marker in SOF_PROCESS:
            body = data[pos + 4 : pos + 2 + length]
            precision, height, width, components = struct.unpack(">BHHB", body[:6])
            result.format = "JPEG"
            result.encoding_process = SOF_PROCESS[marker]
            result.progressive = marker in (0xC2, 0xC6, 0xCA, 0xCE)
            result.bits_per_sample = precision
            result.image_height, result.image_width = height, width
            result.color_components = components
            if components == 3 and len(body) >= 6 + 3 * 3:
                # Sampling factors byte: high 4 bits = horizontal, low 4 = vertical.
                factors = [(body[7 + i * 3] >> 4, body[7 + i * 3] & 0x0F) for i in range(3)]
                if factors[1] == factors[2] == (1, 1):
                    result.ycbcr_subsampling = SUBSAMPLING_NAMES.get(factors[0], f"Unusual ({factors[0][0]} {factors[0][1]})")
                else:
                    result.ycbcr_subsampling = "Unusual (" + ", ".join(f"{h}x{v}" for h, v in factors) + ")"
            return
        pos += 2 + length


def _read_png(data: bytes, result: FileStructureResult) -> None:
    """The IHDR chunk is always first: width, height, bit depth, colour type,
    compression, filter, interlace (13 bytes)."""
    if data[12:16] != b"IHDR" or len(data) < 29:
        return
    width, height, bit_depth, color_type, _compression, _filter, interlace = struct.unpack(">IIBBBBB", data[16:29])
    result.format = "PNG"
    result.image_width, result.image_height = width, height
    result.bit_depth = bit_depth
    result.color_type = PNG_COLOR_TYPES.get(color_type, f"Unknown ({color_type})")
    result.interlaced = interlace == 1


def analyze_file_structure(data: bytes, mime_type: str) -> FileStructureResult:
    """Read the File group of a JPEG or PNG (other formats: nothing yet)."""
    result = FileStructureResult()
    try:
        if mime_type == "image/jpeg":
            _read_jpeg(data, result)
        elif mime_type == "image/png":
            _read_png(data, result)
    except (struct.error, IndexError):
        pass  # broken header: keep whatever was read so far
    return result
