"""
test_ocr.py  -  tests for reading text in photos (services/location/ocr.py).

WHAT IT CHECKS:
    Most tests use a FAKE Tesseract (FakeTesseract below), so they run on any
    PC, installed or not, and we choose exactly what it "reads":
    1. Switched off, not installed, languages missing: a clear status,
       nothing run.
    2. Only installed languages are asked for; missing ones are listed.
    3. Words become lines with confidence, boxes (0-1) and scripts; noise
       and unsure words are dropped; hidden control characters removed, the
       joiners Indic scripts need are kept; long text is cut off.
    4. Problems (too slow, crash, cannot start) become a status, never an
       error for the whole analysis.
    5. What Tesseract gets: a fresh grey PNG with NO metadata, the right way
       up, enlarged or shrunk to a readable size, transparency as white.
    6. How it is started: one thread, a time limit, the "sparse text" mode.
    7. Through the API: every analysis has an `ocr` part; the text and its
       note are in the reply; it never changes the verdict.
    8. If Tesseract IS installed: a real picture with printed words.
    Run with:   uv run pytest
"""

import io
import subprocess

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.schemas.finding import Severity
from app.services.location import ocr

# The real "find the program" function, kept before conftest.py swaps it
# for "not installed" in every test (see no_real_ocr there).
REAL_FIND_TESSERACT = ocr._find_tesseract

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
PUNJABI = "\u0a38\u0a4d\u0a30\u0a40 \u0a39\u0a30\u0a3f\u0a2e\u0a70\u0a26\u0a30"   # ਸ੍ਰੀ ਹਰਿਮੰਦਰ


def word(block: int, text: str, conf: float = 90.0, left: int = 100, top: int = 100, w: int = 80, h: int = 30, line: int = 1) -> str:
    return f"5\t1\t{block}\t1\t{line}\t1\t{left}\t{top}\t{w}\t{h}\t{conf}\t{text}"


def tsv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


class FakeTesseract:
    """Stands in for the tesseract program: answers --version, --list-langs
    and a read, and remembers every call."""

    def __init__(self, read: str = "", languages=("eng", "hin", "pan"), returncode: int = 0, error: Exception | None = None):
        self.read = read
        self.languages = languages
        self.returncode = returncode
        self.error = error
        self.calls: list[dict] = []

    def __call__(self, cmd, data=None, timeout=10.0):
        self.calls.append({"cmd": cmd, "data": data, "timeout": timeout})
        if "--version" in cmd:
            out = "tesseract v5.5.0.20241111\n leptonica-1.85.0\n"
        elif "--list-langs" in cmd:
            out = 'List of available languages in "C:/tessdata/" (%d):\n' % len(self.languages) + "\n".join(self.languages) + "\n"
        else:
            if self.error:
                raise self.error
            out = self.read
        return subprocess.CompletedProcess(cmd, self.returncode if "stdin" in cmd else 0, out.encode("utf-8"), b"")

    @property
    def reads(self) -> list[dict]:
        return [call for call in self.calls if "stdin" in call["cmd"]]


@pytest.fixture
def use(monkeypatch):
    """use(fake, **settings): plug in a fake Tesseract and settings."""
    def plug(fake: FakeTesseract | None, **chosen) -> FakeTesseract | None:
        settings = Settings(**chosen)
        monkeypatch.setattr(ocr, "get_settings", lambda: settings)
        monkeypatch.setattr(ocr, "_find_tesseract", lambda: None if fake is None else "fake-tesseract")
        if fake is not None:
            monkeypatch.setattr(ocr, "_run", fake)
        ocr._engine_info.cache_clear()
        return fake
    yield plug
    ocr._engine_info.cache_clear()


def image_bytes(size=(800, 600), mode="RGB", colour="white", fmt="PNG", exif=None) -> bytes:
    buffer = io.BytesIO()
    image = Image.new(mode, size, colour)
    if exif is not None:
        image.save(buffer, fmt, exif=exif)
    else:
        image.save(buffer, fmt)
    return buffer.getvalue()


def sent_image(fake: FakeTesseract) -> Image.Image:
    return Image.open(io.BytesIO(fake.reads[0]["data"]))


# ------------------------------------------------- off / missing / languages --
def test_switched_off_runs_nothing(use):
    fake = use(FakeTesseract(), ocr_enabled=False)
    result = ocr.analyze_ocr(image_bytes())
    assert result.status == "disabled" and result.findings == []
    assert fake.calls == []


def test_not_installed(use):
    use(None)
    result = ocr.analyze_ocr(image_bytes())
    assert result.status == "unavailable"
    assert "not installed" in result.message
    assert result.findings == []


def test_no_wanted_language_installed(use):
    fake = use(FakeTesseract(languages=("deu", "osd")))
    result = ocr.analyze_ocr(image_bytes())
    assert result.status == "unavailable"
    assert result.missing_languages == ["eng", "hin", "pan"]
    assert fake.reads == []


def test_only_installed_languages_are_used(use):
    fake = use(FakeTesseract(read=tsv(word(1, "Hello")), languages=("eng", "pan", "osd")))
    result = ocr.analyze_ocr(image_bytes())
    assert result.languages == ["eng", "pan"]
    assert result.missing_languages == ["hin"]
    command = fake.reads[0]["cmd"]
    assert command[command.index("-l") + 1] == "eng+pan"
    assert result.engine == "Tesseract 5.5.0.20241111"


# ----------------------------------------------------------- reading text --
def test_words_become_lines_with_boxes_and_scripts(use):
    read = tsv(
        word(1, "Golden", 91.5, left=100, top=50, w=80, h=30),
        word(1, "Temple", 88.0, left=190, top=52, w=90, h=28),
        word(2, PUNJABI.split()[0], 80.2, left=100, top=300, w=200, h=40),
        word(2, PUNJABI.split()[1], 77.0, left=310, top=300, w=200, h=40),
    )
    use(FakeTesseract(read=read))
    result = ocr.analyze_ocr(image_bytes(size=(1000, 800)))     # analysed at 1600 x 1280 (enlarged 1.6x)

    assert result.status == "found"
    assert [line.text for line in result.lines] == ["Golden Temple", PUNJABI]
    assert result.text == "Golden Temple\n" + PUNJABI
    first = result.lines[0]
    assert first.confidence == 89.8
    assert first.script == "Latin"
    assert first.box == [round(100 / 1600, 4), round(50 / 1280, 4), round(180 / 1600, 4), round(30 / 1280, 4)]
    assert result.lines[1].script == "Gurmukhi"
    assert result.scripts == ["Latin", "Gurmukhi"]               # most letters first (12 vs 7: vowel signs are not letters)
    assert result.word_count == 4

    [finding] = result.findings
    assert finding.tool == "ocr" and finding.severity == Severity.INFO
    assert finding.title == "Text found in the image"
    assert "2 lines of text in Latin and Gurmukhi scripts" in finding.detail
    assert finding.evidence == {"lines": 2, "words": 4, "scripts": ["Latin", "Gurmukhi"]}


def test_unsure_words_and_noise_are_dropped(use):
    read = tsv(
        word(1, "maybe", 40.0),                  # unsure
        word(2, "|", 96.0),                      # no letter or digit
        word(3, "ok", 95.0),
        word(4, "x", 95.0),                      # one character: too little for a line
        "4\t1\t5\t1\t1\t0\t0\t0\t10\t10\t-1\t",  # a line row, not a word
        "5\t1\t6\t1\t1\t1\tbad\t0\t10\t10\t90\twrong",   # broken numbers
    )
    use(FakeTesseract(read=read))
    result = ocr.analyze_ocr(image_bytes())
    assert [line.text for line in result.lines] == ["ok"]


def test_hidden_characters_removed_but_indic_joiners_kept(use):
    joined = "\u0915\u094d\u200d\u0937"           # Devanagari with a ZERO WIDTH JOINER
    use(FakeTesseract(read=tsv(word(1, "bad\x1b[31mtext\u200b\ufeff"), word(2, joined))))
    result = ocr.analyze_ocr(image_bytes())
    assert result.lines[0].text == "bad[31mtext"
    assert result.lines[1].text == joined
    assert result.lines[1].script == "Devanagari"


def test_no_text(use):
    use(FakeTesseract(read=tsv()))
    result = ocr.analyze_ocr(image_bytes())
    assert result.status == "no_text"
    assert result.text == "" and result.lines == []
    [finding] = result.findings
    assert finding.title == "No readable text" and finding.severity == Severity.INFO


def test_long_text_is_cut_off(use, monkeypatch):
    monkeypatch.setattr(ocr, "MAX_LINES", 3)
    use(FakeTesseract(read=tsv(*(word(block, f"line{block}") for block in range(1, 8)))))
    result = ocr.analyze_ocr(image_bytes())
    assert len(result.lines) == 3 and result.truncated


def test_one_line_finding_has_no_plural(use):
    use(FakeTesseract(read=tsv(word(1, "Amritsar"))))
    detail = ocr.analyze_ocr(image_bytes()).findings[0].detail
    assert detail.startswith("1 line of text in Latin script could be read.")


# --------------------------------------------------------------- problems --
@pytest.mark.parametrize(("fake", "status", "words"), [
    (FakeTesseract(error=subprocess.TimeoutExpired("tesseract", 20)), "failed", "too long"),
    (FakeTesseract(returncode=1), "failed", "could not read"),
    (FakeTesseract(error=OSError("cannot start")), "unavailable", "could not be started"),
])
def test_problems_become_a_status(use, fake, status, words):
    use(fake)
    result = ocr.analyze_ocr(image_bytes())
    assert result.status == status
    assert words in result.message
    assert result.findings == []


def test_undecodable_picture_is_a_status(use):
    use(FakeTesseract(read=tsv(word(1, "x"))))
    result = ocr.analyze_ocr(b"not an image at all")
    assert result.status == "failed"


# ---------------------------------------------------- what Tesseract gets --
def test_tesseract_gets_a_clean_grey_png_without_metadata(use):
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"                     # Make
    exif[0x0112] = 6                               # Orientation: rotate 90 degrees
    fake = use(FakeTesseract(read=tsv()))
    ocr.analyze_ocr(image_bytes(size=(2000, 1500), fmt="JPEG", exif=exif.tobytes()))

    sent = sent_image(fake)
    assert sent.format == "PNG" and sent.mode == "L"
    assert sent.size == (1500, 2000)               # turned the right way up
    assert not sent.getexif() and "exif" not in sent.info
    assert b"SecretCam" not in fake.reads[0]["data"]


@pytest.mark.parametrize(("size", "expected"), [
    ((400, 300), (1000, 750)),                     # small: enlarged at most 2.5x
    ((1000, 500), (1600, 800)),                    # enlarged to 1600 on the long side
    ((2000, 1000), (2000, 1000)),                  # already fine
    ((6000, 4000), (2400, 1600)),                  # big: shrunk to 2400
])
def test_picture_size_for_reading(use, size, expected):
    fake = use(FakeTesseract(read=tsv()))
    result = ocr.analyze_ocr(image_bytes(size=size))
    assert sent_image(fake).size == expected
    assert (result.analysed_width, result.analysed_height) == expected


def test_transparent_parts_become_white(use):
    fake = use(FakeTesseract(read=tsv()))
    ocr.analyze_ocr(image_bytes(size=(1600, 1200), mode="RGBA", colour=(0, 0, 0, 0)))
    assert sent_image(fake).getpixel((10, 10)) == 255


def test_reads_with_sparse_text_mode_and_tsv(use):
    fake = use(FakeTesseract(read=tsv()), ocr_timeout_s=7.5)
    ocr.analyze_ocr(image_bytes())
    call = fake.reads[0]
    assert call["cmd"][:3] == ["fake-tesseract", "stdin", "stdout"]
    assert call["cmd"][-3:] == ["--psm", "11", "tsv"]
    assert call["timeout"] == 7.5


def test_started_with_one_thread_and_a_time_limit(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    ocr._run(["tesseract", "--version"], timeout=3.0)
    assert seen["env"]["OMP_THREAD_LIMIT"] == "1"
    assert seen["timeout"] == 3.0
    assert seen["capture_output"] is True and seen["check"] is False


# ------------------------------------------------------------ through the API --
def test_every_analysis_has_an_ocr_part(client, png_bytes):
    body = client.post("/api/analyze", files={"file": ("a.png", png_bytes, "image/png")}).json()
    assert body["ocr"]["status"] == "unavailable"            # conftest: "not installed"
    assert not any(f["tool"] == "ocr" for f in body["findings"])


def test_api_returns_the_text_and_keeps_the_verdict(client, png_bytes, use):
    use(FakeTesseract(read=tsv(word(1, "Golden"), word(1, "Temple", left=190), word(2, PUNJABI.split()[0], top=300))))
    body = client.post("/api/analyze", files={"file": ("a.png", png_bytes, "image/png")}).json()
    assert body["ocr"]["status"] == "found"
    assert body["ocr"]["text"].startswith("Golden Temple")
    assert body["ocr"]["lines"][0]["box"][0] > 0
    [note] = [f for f in body["findings"] if f["tool"] == "ocr"]
    assert note["severity"] == "info"
    assert body["verdict"] == "authentic"                       # text alone changes nothing


# --------------------------------------------------------- finding the program --
def test_tesseract_cmd_setting(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr, "_find_tesseract", REAL_FIND_TESSERACT)
    program = tmp_path / "tesseract.exe"
    program.write_bytes(b"")
    monkeypatch.setattr(ocr, "get_settings", lambda: Settings(tesseract_cmd=str(program)))
    assert ocr._find_tesseract() == str(program)
    monkeypatch.setattr(ocr, "get_settings", lambda: Settings(tesseract_cmd=str(tmp_path / "missing.exe")))
    assert ocr._find_tesseract() is None


# ------------------------------------------------- the real thing, if installed --
def test_real_tesseract_reads_printed_words(monkeypatch):
    monkeypatch.setattr(ocr, "get_settings", lambda: Settings())
    monkeypatch.setattr(ocr, "_find_tesseract", REAL_FIND_TESSERACT)
    ocr._engine_info.cache_clear()
    if ocr._find_tesseract() is None:
        pytest.skip("Tesseract is not installed on this PC")

    image = Image.new("RGB", (1400, 400), "white")
    font = ImageFont.load_default(size=96)
    ImageDraw.Draw(image).text((60, 140), "GOLDEN TEMPLE 2026", fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")

    result = ocr.analyze_ocr(buffer.getvalue())
    assert result.status == "found", result.message
    assert "GOLDEN" in result.text.upper() and "2026" in result.text
    assert "Latin" in result.scripts
