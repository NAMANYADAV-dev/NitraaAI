"""
test_service_traces.py  -  WhatsApp / Facebook / Telegram ... traces
(services/forensics/service_traces.py).

WHAT IT CHECKS:
    1. App file names are recognised (with the date in the name), and
       normal camera names are not.
    2. Meta's "FBMD" IPTC note is found inside the file.
    3. App sizes count only for a JPEG without camera metadata ("possibly").
    4. Strong clues win over weak ones; findings are INFO and never score.
    5. A whole analysis returns `service` and the finding.
    Run with:   uv run pytest
"""

import io

import pytest
from PIL import Image

from app.schemas.finding import Severity
from app.services.forensics.service_traces import analyze_service_traces
from app.services.scoring import score_findings


def traces(name="photo.jpg", data=b"", width=4000, height=3000, has_exif=True, is_jpeg=True):
    return analyze_service_traces(data, name, width, height, has_exif, is_jpeg)


# ----------------------------------------------------------- 1. file names --
@pytest.mark.parametrize("name, service, saved_on", [
    ("IMG-20240301-WA0012.jpg", "WhatsApp", "2024-03-01"),
    ("img-20231225-wa0003.jpeg", "WhatsApp", "2023-12-25"),
    ("WhatsApp Image 2024-03-01 at 10.20.00.jpeg", "WhatsApp", "2024-03-01"),
    ("WhatsApp Image 2024-03-01 at 10.20.00 (1).jpeg", "WhatsApp", "2024-03-01"),
    ("photo_2024-03-01_10-20-00.jpg", "Telegram", "2024-03-01"),
    ("photo_2024-03-01 10.20.00.jpeg", "Telegram", "2024-03-01"),
    ("signal-2024-03-01-102000.jpg", "Signal", "2024-03-01"),
    ("FB_IMG_1709288400000.jpg", "Facebook", None),
    ("431234567_1234567890123456_1234567890123456789_n.jpg", "Facebook or Instagram", None),
    ("Snapchat-1234567890.jpg", "Snapchat", None),
])
def test_app_names(name, service, saved_on):
    result = traces(name)
    assert result.service == service
    assert result.saved_on == saved_on
    assert result.clues[0].kind == "file name"
    assert result.clues[0].strength == "strong"
    finding = result.findings[0]
    assert finding.severity == Severity.INFO
    assert finding.tool == "service"
    assert finding.title.startswith(f"Shared through {service}")


def test_title_has_the_date():
    assert traces("IMG-20240301-WA0012.jpg").findings[0].title == "Shared through WhatsApp, saved 2024-03-01"


@pytest.mark.parametrize("name", [
    "IMG_20240301_102000.jpg",         # Android camera
    "IMG_2041.HEIC",                   # iPhone
    "DSC01234.JPG",                    # Sony
    "PXL_20240301_102000123.jpg",      # Pixel
    "Screenshot_20240301-102000.png",
    "photo.jpg",
    "my WA0012 photo.jpg",             # WA in the middle only
    "IMG-20241399-WA0001.jpg",         # shape fits, impossible date: still WhatsApp, no date
    "",
])
def test_ordinary_names(name):
    result = traces(name)
    if name.startswith("IMG-2024"):
        assert result.service == "WhatsApp" and result.saved_on is None
    else:
        assert result.service is None
        assert result.findings == []


# ---------------------------------------------------------- 2. FBMD inside --
def test_fbmd_note_is_found():
    data = b"\xff\xd8\xff\xed\x00\x40Photoshop 3.0\x008BIM\x04\x04" + b"\x1c\x02\x67\x00\x20FBMD01000ac2030000" + b"\x00" * 100
    result = traces("upload.jpg", data=data)
    assert result.service == "Facebook or Instagram"
    assert result.clues[0].kind == "inside the file"


def test_fbmd_far_into_the_file_is_ignored():
    data = b"\xff\xd8" + b"\x00" * (300 * 1024) + b"FBMD"
    assert traces("upload.jpg", data=data).service is None


def test_name_and_fbmd_together():
    result = traces("FB_IMG_1709288400000.jpg", data=b"xxFBMD01")
    assert len(result.clues) == 2
    assert result.findings[0].title == "Shared through Facebook"   # the more exact name


# --------------------------------------------------------- 3. weak: sizes --
@pytest.mark.parametrize("width, height, app", [
    (1600, 1200, "WhatsApp"),
    (1200, 1600, "WhatsApp"),           # portrait
    (1280, 960, "Telegram"),
    (2560, 1920, "Telegram (HD)"),
    (1080, 1350, "Instagram"),          # 4:5 portrait: long side 1350, see below
    (1440, 1080, "Instagram"),
    (2048, 1536, "Facebook"),
])
def test_app_sizes(width, height, app):
    result = traces("upload.jpg", width=width, height=height, has_exif=False)
    if max(width, height) == 1350:
        assert result.findings == []    # 1350 is not one of the sizes
        return
    assert result.service is None
    assert result.possible == [app]
    assert result.findings[0].title == f"Possibly shared through {app}"
    assert "only fits a pattern" in result.findings[0].detail


@pytest.mark.parametrize("has_exif, is_jpeg, size", [
    (True, True, 1600),      # camera metadata still there: not an app copy
    (False, False, 1600),    # a PNG
    (False, True, 1601),     # not an app size
])
def test_sizes_need_a_bare_jpeg(has_exif, is_jpeg, size):
    assert traces("upload.jpg", width=size, height=1200, has_exif=has_exif, is_jpeg=is_jpeg).findings == []


# ------------------------------------------------- 4. strong wins, no score --
def test_strong_clue_wins_and_weak_is_listed():
    result = traces("photo_2024-03-01_10-20-00.jpg", width=1600, height=1200, has_exif=False)
    assert result.service == "Telegram"
    assert result.possible == ["WhatsApp"]
    assert len(result.findings) == 1
    assert result.findings[0].title.startswith("Shared through Telegram")


def test_two_different_apps_are_both_named():
    result = traces("IMG-20240301-WA0012.jpg", data=b"xxFBMD01")
    assert result.findings[0].title == "Shared through Facebook or Instagram and WhatsApp, saved 2024-03-01"


def test_never_changes_the_score():
    findings = traces("IMG-20240301-WA0012.jpg", data=b"FBMD", width=1600, height=1200, has_exif=False).findings
    assert findings
    assert score_findings(findings).risk_score == 0


# ------------------------------------------------------- 5. whole analysis --
def test_whole_analysis(client):
    buffer = io.BytesIO()
    Image.new("RGB", (1600, 1200), (90, 140, 200)).save(buffer, format="JPEG", quality=80)
    response = client.post("/api/analyze", files={"file": ("IMG-20240301-WA0012.jpg", buffer.getvalue(), "image/jpeg")})
    assert response.status_code == 200
    result = response.json()
    assert result["service"]["service"] == "WhatsApp"
    assert result["service"]["saved_on"] == "2024-03-01"
    assert result["service"]["possible"] == []          # the size says WhatsApp too
    titles = [f["title"] for f in result["findings"]]
    assert "Shared through WhatsApp, saved 2024-03-01" in titles
