"""
ocr.py  -  Phase 5: read the TEXT inside a photo (OCR) with Tesseract.

WHAT IT DOES:
    `analyze_ocr(data) -> OcrResult` finds words in the picture - shop
    signs, road signs, boards, number plates, posters - and gives back:
        - the text, line by line, with how sure the reader is (0-100)
        - where each line is in the picture (a box, as fractions of the
          width/height, so the website can draw it on any image size)
        - which writing systems were found (Latin, Devanagari, Gurmukhi ...)
    Languages: English, Hindi and Punjabi by default (OCR_LANGUAGES), and
    only the ones actually installed are used.

    The text is a CLUE to where a photo was taken (a Punjabi shop sign, a
    PIN code, a street name). Later, the Gemini place guess and the GPS
    cross-check use it. It never changes the risk score: "ocr" is not an
    editing tool in scoring.py.

PRIVACY:
    Tesseract runs on OUR server. Nothing is sent anywhere, no key needed.

HOW TESSERACT IS CALLED (and why not pytesseract):
    Tesseract is a separate program. We start it directly with `subprocess`
    (pytesseract does the same thing underneath): one less package, and we
    control the time limit and the threads ourselves.
        tesseract stdin stdout -l eng+hin+pan --psm 11 tsv
    - stdin/stdout: the picture goes in through a pipe and the answer comes
      back the same way. No temporary files: the image never touches disk.
    - --psm 11 "sparse text": find text anywhere, in any order. Photos have
      a few scattered signs, not a page of paragraphs.
    - tsv: one row per word, with its box and confidence.
    - OMP_THREAD_LIMIT=1: one CPU per OCR, so two analyses at once (the
      slots in core/analysis_gate.py) cannot take over the whole server.

SAFETY:
    Tesseract never sees the uploaded FILE. We decode it with Pillow (which
    already passed the security gate), turn it into plain grey pixels, and
    hand Tesseract a fresh PNG we made ourselves - no metadata, no tricks
    in the file format reach it. The words it returns are untrusted text:
    control characters are removed and the amount is limited. (React shows
    them as plain text; Gemini will get them marked as data, not orders.)

NOT INSTALLED?
    Then status = "unavailable" and the rest of the analysis is unchanged.
    Install: Windows - the UB Mannheim installer (tick Hindi and Punjabi
    under "Additional language data"); Docker - apt packages tesseract-ocr,
    tesseract-ocr-hin, tesseract-ocr-pan.
"""

import io
import os
import re
import shutil
import subprocess
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.schemas.finding import Finding, Severity

TOOL = "ocr"

MAX_SIDE = 2400        # bigger pictures are shrunk first (time and memory)
MIN_SIDE = 1600        # smaller ones are enlarged: Tesseract misses tiny letters
MAX_UPSCALE = 2.5
MIN_CONFIDENCE = 55    # words the reader is less sure of are dropped (noise)
MIN_LINE_CHARS = 2     # a line needs at least 2 letters/digits ("|" is noise)
MAX_LINES = 200
MAX_TEXT = 5000        # characters kept in total
SCRIPT_MIN_LETTERS = 3

# Where the Windows installer puts tesseract.exe, if it is not on PATH.
WINDOWS_DEFAULTS = (
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
)

Status = Literal["found", "no_text", "unavailable", "disabled", "failed"]


class OcrLine(BaseModel):
    """One line of text found in the picture."""

    text: str
    confidence: float = Field(..., description="How sure the reader is, 0-100 (average of its words)")
    box: list[float] = Field(..., description="[x, y, width, height] as fractions (0-1) of the picture")
    script: str | None = Field(None, description='Main writing system of the line, e.g. "Gurmukhi"')


class OcrResult(BaseModel):
    status: Status = "unavailable"
    message: str | None = None            # why there is no text (not installed, too slow ...)
    engine: str | None = None             # e.g. "Tesseract 5.5.0"
    languages: list[str] = []             # Tesseract codes used, e.g. ["eng", "hin", "pan"]
    missing_languages: list[str] = []     # asked for in OCR_LANGUAGES but not installed
    analysed_width: int | None = None
    analysed_height: int | None = None
    text: str = ""                        # all lines, one per row
    lines: list[OcrLine] = []
    scripts: list[str] = []               # most letters first
    word_count: int = 0
    truncated: bool = False               # more text than MAX_LINES / MAX_TEXT
    findings: list[Finding] = []


# ---------------------------------------------------------------------------
# Finding Tesseract and what it can read
# ---------------------------------------------------------------------------
def _find_tesseract() -> str | None:
    """The tesseract program: TESSERACT_CMD, then PATH, then Windows' usual places."""
    configured = get_settings().tesseract_cmd.strip()
    if configured:
        return configured if Path(configured).is_file() or shutil.which(configured) else None
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    for candidate in WINDOWS_DEFAULTS:
        if candidate.is_file():
            return str(candidate)
    return None


def _run(cmd: list[str], data: bytes | None = None, timeout: float = 10.0) -> subprocess.CompletedProcess:
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    return subprocess.run(
        cmd,
        input=data,
        capture_output=True,
        timeout=timeout,
        env=env,
        check=False,
        # No console window flashing on Windows.
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


@lru_cache(maxsize=4)
def _engine_info(cmd: str) -> tuple[str | None, frozenset[str]]:
    """("Tesseract 5.5.0", {"eng", "hin", ...}) - asked once per program."""
    version = None
    try:
        out = _run([cmd, "--version"]).stdout.decode("utf-8", "replace")
        match = re.search(r"tesseract\s+v?(\d+(?:\.\d+)*)", out, re.IGNORECASE)
        version = f"Tesseract {match.group(1)}" if match else None
        listing = _run([cmd, "--list-langs"]).stdout.decode("utf-8", "replace").splitlines()
    except (OSError, subprocess.SubprocessError):
        return None, frozenset()
    # First line is a header: 'List of available languages in "..." (3):'
    languages = frozenset(line.strip() for line in listing[1:] if re.fullmatch(r"[A-Za-z_]+", line.strip()))
    return version, languages


# ---------------------------------------------------------------------------
# Preparing the picture
# ---------------------------------------------------------------------------
def _prepare(data: bytes) -> tuple[bytes, int, int]:
    """A clean grey PNG for Tesseract, the right way up, at a good size."""
    with Image.open(io.BytesIO(data)) as opened:
        image = ImageOps.exif_transpose(opened)           # as the browser shows it
        if image.mode in ("RGBA", "LA", "P"):
            # Transparent parts become white, like on a page.
            rgba = image.convert("RGBA")
            image = Image.new("RGBA", rgba.size, "white")
            image.alpha_composite(rgba)
        grey = image.convert("L")

    width, height = grey.size
    longest = max(width, height)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
    elif longest < MIN_SIDE:
        scale = min(MAX_UPSCALE, MIN_SIDE / longest)
    else:
        scale = 1.0
    if scale != 1.0:
        grey = grey.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    grey.save(out, "PNG")                                 # pixels only, no metadata
    return out.getvalue(), grey.width, grey.height


# ---------------------------------------------------------------------------
# Reading Tesseract's answer
# ---------------------------------------------------------------------------
_ALNUM = re.compile(r"\w", re.UNICODE)   # a letter or digit, in any script


def _clean(word: str) -> str:
    # Keep ZERO WIDTH JOINER/NON-JOINER (U+200C/U+200D): Devanagari and
    # Gurmukhi use them inside words. Remove every other invisible character.
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u200b\u2028\u2029\ufeff]", "", word).strip()


def _script_of(char: str) -> str | None:
    """'Gurmukhi' for 'ਪ', 'Latin' for 'a', None for digits and marks."""
    if not char.isalpha():
        return None
    try:
        return unicodedata.name(char).split()[0].title()
    except ValueError:
        return None


def _main_script(text: str) -> str | None:
    counts: dict[str, int] = {}
    for char in text:
        script = _script_of(char)
        if script:
            counts[script] = counts.get(script, 0) + 1
    return max(counts, key=counts.get) if counts else None


def _parse_tsv(tsv: str, width: int, height: int) -> tuple[list[OcrLine], int, bool]:
    """Words -> lines. Returns (lines, kept word count, truncated?)."""
    groups: dict[tuple[str, str, str, str], list[tuple[str, float, int, int, int, int]]] = {}
    rows = tsv.splitlines()
    for row in rows[1:]:                                  # first row = column names
        cells = row.split("\t")
        if len(cells) < 12 or cells[0] != "5":            # level 5 = a word
            continue
        word = _clean(cells[11])
        try:
            confidence = float(cells[10])
            left, top, w, h = (int(cells[i]) for i in (6, 7, 8, 9))
        except ValueError:
            continue
        if confidence < MIN_CONFIDENCE or not _ALNUM.search(word):
            continue
        groups.setdefault((cells[1], cells[2], cells[3], cells[4]), []).append((word, confidence, left, top, w, h))

    lines: list[OcrLine] = []
    words_kept = 0
    total_chars = 0
    truncated = False
    for words in groups.values():                        # dicts keep Tesseract's reading order
        text = " ".join(word for word, *_ in words)
        if len(_ALNUM.findall(text)) < MIN_LINE_CHARS:
            continue
        if len(lines) >= MAX_LINES or total_chars + len(text) > MAX_TEXT:
            truncated = True
            break
        left = min(l for _, _, l, _, _, _ in words)
        top = min(t for _, _, _, t, _, _ in words)
        right = max(l + w for _, _, l, _, w, _ in words)
        bottom = max(t + h for _, _, _, t, _, h in words)
        lines.append(OcrLine(
            text=text,
            confidence=round(sum(c for _, c, *_ in words) / len(words), 1),
            box=[round(left / width, 4), round(top / height, 4),
                 round((right - left) / width, 4), round((bottom - top) / height, 4)],
            script=_main_script(text),
        ))
        words_kept += len(words)
        total_chars += len(text) + 1
    return lines, words_kept, truncated


def _scripts(lines: list[OcrLine]) -> list[str]:
    counts: dict[str, int] = {}
    for line in lines:
        for char in line.text:
            script = _script_of(char)
            if script:
                counts[script] = counts.get(script, 0) + 1
    return [s for s, n in sorted(counts.items(), key=lambda item: -item[1]) if n >= SCRIPT_MIN_LETTERS]


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def analyze_ocr(data: bytes) -> OcrResult:
    """Read the text in the picture. Never raises: problems become a status."""
    settings = get_settings()
    if not settings.ocr_enabled:
        return OcrResult(status="disabled", message="Text reading is switched off on this server.")

    cmd = _find_tesseract()
    if cmd is None:
        return OcrResult(status="unavailable", message="The text reader (Tesseract) is not installed on this server.")
    engine, installed = _engine_info(cmd)

    wanted = [code.strip() for code in settings.ocr_languages.split("+") if code.strip()]
    languages = [code for code in wanted if code in installed]
    missing = [code for code in wanted if code not in installed]
    if not languages:
        return OcrResult(
            status="unavailable", engine=engine, missing_languages=missing,
            message="None of the text languages (" + ", ".join(wanted) + ") are installed for Tesseract.",
        )

    try:
        png, width, height = _prepare(data)
    except Exception:                                     # Pillow could not decode: nothing to read
        return OcrResult(status="failed", engine=engine, message="The picture could not be prepared for reading.")

    try:
        done = _run([cmd, "stdin", "stdout", "-l", "+".join(languages), "--psm", "11", "tsv"],
                    data=png, timeout=settings.ocr_timeout_s)
    except subprocess.TimeoutExpired:
        return OcrResult(status="failed", engine=engine, languages=languages, missing_languages=missing,
                         message="Reading the text took too long and was stopped.")
    except OSError:
        return OcrResult(status="unavailable", message="The text reader (Tesseract) could not be started.")
    if done.returncode != 0:
        return OcrResult(status="failed", engine=engine, languages=languages, missing_languages=missing,
                         message="The text reader could not read this picture.")

    lines, word_count, truncated = _parse_tsv(done.stdout.decode("utf-8", "replace"), width, height)
    scripts = _scripts(lines)
    result = OcrResult(
        status="found" if lines else "no_text",
        engine=engine,
        languages=languages,
        missing_languages=missing,
        analysed_width=width,
        analysed_height=height,
        text="\n".join(line.text for line in lines),
        lines=lines,
        scripts=scripts,
        word_count=word_count,
        truncated=truncated,
    )

    if lines:
        written = ""
        if scripts:
            written = f" in {_list(scripts)} script" + ("s" if len(scripts) > 1 else "")
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="Text found in the image",
            detail=(
                f"{len(lines)} line{'s' if len(lines) != 1 else ''} of text{written} could be read. "
                "Signs, boards and posters can show where a photo was taken."
            ),
            evidence={"lines": len(lines), "words": word_count, "scripts": scripts},
        ))
    else:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="No readable text",
            detail="No text could be read. Small, blurred, slanted or decorative letters are often missed.",
        ))
    return result


def _list(items: list[str]) -> str:
    """["Latin", "Gurmukhi", "Devanagari"] -> "Latin, Gurmukhi and Devanagari"."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
