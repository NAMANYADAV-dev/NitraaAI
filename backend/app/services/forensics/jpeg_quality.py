"""
jpeg_quality.py  -  Phase 2 tool: estimate the JPEG quality a photo was last saved at.

WHAT IT DOES:
    `analyze_jpeg_quality(data)` reads the JPEG's "quantization tables" and
    works out roughly which quality setting (1-100) produced them. It returns
    a JpegQualityResult with the estimate, the raw tables, and Findings.

HOW JPEG COMPRESSION WORKS (short version):
    JPEG cuts the picture into 8x8 pixel blocks and stores each block as 64
    "frequency" numbers. A quantization table (64 numbers) says how much to
    round off each frequency: big numbers = more rounding = smaller file and
    lower quality. Every JPEG stores its tables inside the file, so we can
    read exactly how hard it was compressed.

    Most software (libjpeg, which Pillow, GIMP, browsers and many phones use)
    builds its tables by SCALING two standard tables from the JPEG standard
    (Annex K) by the chosen quality. So we try every quality 1..100, scale the
    standard tables the same way, and pick the closest match.

WHY IT MATTERS FOR FORENSICS:
    - Error Level Analysis (the next tool) needs this number: it re-saves the
      image at a known quality and compares.
    - Very low quality often means the photo was re-shared through apps or
      re-saved several times, which also wipes out fine evidence.
    - Tables that match NO standard quality come from a camera's own firmware
      or from certain editors (Photoshop has its own 0-12 scale), which tells
      us something about where the file was last saved.
"""

import io

from PIL import Image
from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

TOOL = "jpeg-quality"

# The two standard tables from the JPEG standard (ITU-T T.81, Annex K),
# written row by row (the "natural" order of the 8x8 block).
STD_LUMINANCE = [
    16, 11, 10, 16, 24, 40, 51, 61,
    12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77,
    24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101,
    72, 92, 95, 98, 112, 100, 103, 99,
]
STD_CHROMINANCE = [
    17, 18, 24, 47, 99, 99, 99, 99,
    18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99,
    47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
]

# Inside the file, tables may be stored in "zig-zag" order (a diagonal walk
# through the 8x8 block). ZIGZAG[i] = the natural position of zig-zag item i.
# We compare in both orders, so the result does not depend on how the
# library hands the table to us.
ZIGZAG = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
]

# Average difference per table value below which we call it a standard table.
# 0 = exact match. A little slack allows for tiny rounding differences.
STANDARD_MATCH_LIMIT = 0.5

# At or below this quality, the image is strongly compressed. (75 is the
# default of many tools and very common on the web, so it is NOT flagged.)
LOW_QUALITY = 70


class JpegQualityResult(BaseModel):
    """What the JPEG quality tool found."""

    is_jpeg: bool = False
    # Best estimate of the quality setting, 1-100 (None if not a JPEG).
    estimated_quality: int | None = None
    # True = the tables are the standard ones scaled to that quality.
    # False = custom tables (camera firmware or certain editors): the
    # estimate is then only the nearest standard equivalent.
    standard_tables: bool | None = None
    table_count: int = 0
    # The raw tables, 64 numbers each (for the expert view).
    luminance_table: list[int] | None = None
    chrominance_table: list[int] | None = None
    findings: list[Finding] = Field(default_factory=list)


def _scaled(table: list[int], quality: int) -> list[int]:
    """Scale a standard table to a quality the way libjpeg does.
    Quality 50 = the table as written; above 50 = smaller numbers (better)."""
    scale = 5000 / quality if quality < 50 else 200 - 2 * quality
    return [min(255, max(1, int((value * scale + 50) // 100))) for value in table]


def _difference(table: list[int], reference: list[int]) -> float:
    """Average difference per value between the file's table and a reference,
    trying both natural and zig-zag order and keeping the better one."""
    natural = sum(abs(a - b) for a, b in zip(table, reference)) / 64
    in_zigzag = [reference[ZIGZAG[i]] for i in range(64)]
    zigzag = sum(abs(a - b) for a, b in zip(table, in_zigzag)) / 64
    return min(natural, zigzag)


def _estimate(luma: list[int], chroma: list[int] | None) -> tuple[int, float]:
    """Try every quality 1..100; return (best quality, its average difference)."""
    best_quality, best_error = 50, float("inf")
    for quality in range(1, 101):
        error = _difference(luma, _scaled(STD_LUMINANCE, quality))
        if chroma is not None:
            error = (error + _difference(chroma, _scaled(STD_CHROMINANCE, quality))) / 2
        if error < best_error:
            best_quality, best_error = quality, error
    return best_quality, best_error


def analyze_jpeg_quality(data: bytes) -> JpegQualityResult:
    """Estimate the JPEG quality of an image already checked by the security gate."""
    result = JpegQualityResult()

    try:
        with Image.open(io.BytesIO(data)) as img:
            # Only JPEGs have quantization tables. For PNG/WebP/... this tool
            # simply does not apply, so it returns quietly with no findings.
            if img.format != "JPEG":
                return result
            # {table_id: [64 numbers]}. Table 0 = luminance (brightness),
            # table 1 = chrominance (colour). Grayscale JPEGs have only table 0.
            tables = {key: list(values) for key, values in getattr(img, "quantization", {}).items()}
    except Exception:
        return result  # unreadable tables: nothing to report

    result.is_jpeg = True
    result.table_count = len(tables)
    luma = tables.get(0)
    chroma = tables.get(1)
    if not luma or len(luma) != 64 or (chroma is not None and len(chroma) != 64):
        return result  # unusual or broken tables: do not guess

    result.luminance_table = luma
    result.chrominance_table = chroma

    quality, error = _estimate(luma, chroma)
    result.estimated_quality = quality
    result.standard_tables = error <= STANDARD_MATCH_LIMIT

    # ---- Findings ----
    if result.standard_tables:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title=f"Last saved at JPEG quality {quality}",
            detail=(
                "The compression tables are the standard ones scaled to this quality, as used by "
                "most apps, browsers and many phones."
            ),
            evidence={"quality": quality},
        ))
    else:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title=f"Custom compression tables (close to quality {quality})",
            detail=(
                "These tables do not match any standard quality setting. Camera firmware and some "
                "editors (Photoshop, for example) use their own tables, so the quality shown is "
                "only the nearest standard equivalent."
            ),
            evidence={"nearest_quality": quality, "average_difference": round(error, 2)},
        ))

    if quality <= LOW_QUALITY:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.LOW,
            title="Strongly compressed",
            detail=(
                f"Quality {quality} is low. Photos are often squeezed like this when they are shared "
                "through social media or messengers, or saved again and again. Each re-save wipes "
                "out fine detail, which also makes edits harder to detect."
            ),
            evidence={"quality": quality},
        ))

    return result
