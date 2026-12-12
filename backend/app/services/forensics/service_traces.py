"""
service_traces.py  -  Did the photo pass through WhatsApp, Facebook, Telegram ...?

WHAT IT DOES:
    `analyze_service_traces(...)` looks for the marks chat and social apps
    leave on a photo they send or save:

    STRONG clues (they name the app):
        File name   WhatsApp   IMG-20240301-WA0012.jpg,
                               WhatsApp Image 2024-03-01 at 10.20.00.jpeg
                    Telegram   photo_2024-03-01_10-20-00.jpg
                    Signal     signal-2024-03-01-102000.jpg
                    Facebook   FB_IMG_1709288400000.jpg (saved from the app),
                    / Instagram 431234567_1234567890_1234567890123_n.jpg
                               (Meta's download names)
                    Snapchat   Snapchat-123456789.jpg
        Inside      Facebook / Instagram add an IPTC note starting "FBMD".

    WEAK clues (they only fit a pattern, so "possibly"):
        A JPEG with NO camera metadata whose longest side is a size these
        apps shrink to: 1600 (WhatsApp), 1280 / 2560 (Telegram),
        1080 / 1440 (Instagram), 720 / 960 / 2048 (Facebook).

WHY IT MATTERS:
    These apps remove the metadata and save the photo again at their own
    quality. That wipes out much of the evidence the other checks look for,
    so "No signs found" means less for such a photo. A file name can be
    changed by anyone, so the findings say what was seen, not a verdict.
    All findings are INFO: they explain, they never change the score.
"""

import re

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity

# (service, pattern, what the name tells). Matched against the cleaned name.
NAME_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("WhatsApp", re.compile(r"^(?:IMG|VID|PTT|STK)-(\d{4})(\d{2})(\d{2})-WA\d{3,}", re.I),
     "WhatsApp names the photos it saves IMG-<date>-WA<number>"),
    ("WhatsApp", re.compile(r"^WhatsApp Image (\d{4})-(\d{2})-(\d{2}) at ", re.I),
     "WhatsApp (desktop and web) names downloads \"WhatsApp Image <date> at <time>\""),
    ("Telegram", re.compile(r"^photo_(\d{4})-(\d{2})-(\d{2})[_ ]\d{2}[-.]\d{2}[-.]\d{2}", re.I),
     "Telegram names the photos it saves photo_<date>_<time>"),
    ("Signal", re.compile(r"^signal-(\d{4})-(\d{2})-(\d{2})-\d{6}", re.I),
     "Signal names the photos it saves signal-<date>-<time>"),
    ("Facebook", re.compile(r"^FB_IMG_\d{13}", re.I),
     "The Facebook app names the photos it saves FB_IMG_<number>"),
    ("Facebook or Instagram", re.compile(r"^\d{5,}_\d{5,}_\d{5,}_[nobst]\.(?:jpe?g|webp|png)$", re.I),
     "Facebook and Instagram name downloaded photos <number>_<number>_<number>_n"),
    ("Snapchat", re.compile(r"^Snapchat-\d{6,}", re.I),
     "Snapchat names the photos it saves Snapchat-<number>"),
]

# Longest side (px) these apps shrink photos to.
APP_SIZES: dict[int, str] = {
    1600: "WhatsApp",
    1280: "Telegram",
    2560: "Telegram (HD)",
    1080: "Instagram",
    1440: "Instagram",
    720: "Facebook",
    960: "Facebook",
    2048: "Facebook",
}

# Facebook / Instagram put "FBMD..." in the IPTC block (APP13) near the start.
FBMD_SEARCH_BYTES = 256 * 1024


class ServiceClue(BaseModel):
    """One mark an app left."""

    service: str             # "WhatsApp", "Telegram (HD)", ...
    kind: str                # "file name", "inside the file", "size"
    strength: str            # "strong" (names the app) or "weak" (fits a pattern)
    text: str                # what was seen, in plain words


class ServiceTracesResult(BaseModel):
    """Which app the photo probably passed through, and why we think so."""

    service: str | None = None       # the app, when a strong clue names it
    possible: list[str] = Field(default_factory=list)   # apps a weak clue fits
    saved_on: str | None = None      # date in the app's file name, "2024-03-01"
    clues: list[ServiceClue] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


def _name_clues(filename: str) -> tuple[list[ServiceClue], str | None]:
    clues: list[ServiceClue] = []
    saved_on = None
    for service, pattern, meaning in NAME_PATTERNS:
        match = pattern.match(filename)
        if not match:
            continue
        if match.groups():
            year, month, day = match.groups()[:3]
            if 1990 <= int(year) <= 2100 and 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
                saved_on = f"{year}-{month}-{day}"
        clues.append(ServiceClue(service=service, kind="file name", strength="strong",
                                 text=f'Name "{filename}": {meaning}.'))
        break  # one name matches one app
    return clues, saved_on


def analyze_service_traces(
    data: bytes,
    filename: str,
    width: int,
    height: int,
    has_exif: bool,
    is_jpeg: bool,
) -> ServiceTracesResult:
    """Look for app marks. Never raises on odd input; finds nothing instead."""
    result = ServiceTracesResult()
    clues, result.saved_on = _name_clues(filename or "")

    if b"FBMD" in data[:FBMD_SEARCH_BYTES]:
        clues.append(ServiceClue(
            service="Facebook or Instagram", kind="inside the file", strength="strong",
            text='The file has an IPTC note starting "FBMD", which Facebook and Instagram add to photos they serve.',
        ))

    long_side = max(width, height)
    if is_jpeg and not has_exif and long_side in APP_SIZES:
        app = APP_SIZES[long_side]
        clues.append(ServiceClue(
            service=app, kind="size", strength="weak",
            text=f"A JPEG with no camera metadata, {long_side} px on its longest side: {app} shrinks photos to this size.",
        ))

    result.clues = clues
    strong = [clue for clue in clues if clue.strength == "strong"]
    weak = [clue for clue in clues if clue.strength == "weak"]
    if strong:
        result.service = strong[0].service
    result.possible = [clue.service for clue in weak if clue.service != result.service]

    if strong:
        # "Facebook" + "Facebook or Instagram" -> just "Facebook".
        found = {clue.service for clue in strong}
        names = sorted(n for n in found if not any(o != n and o in n for o in found))
        title = f"Shared through {' and '.join(names)}"
        if result.saved_on:
            title += f", saved {result.saved_on}"
        result.findings.append(Finding(
            tool="service",
            severity=Severity.INFO,
            title=title[:120],
            detail=(
                " ".join(clue.text for clue in strong) + " Apps like this remove most metadata and save the photo "
                "again, which hides many editing traces, so \"No signs found\" means less here. "
                "A file name can be changed by anyone."
            ),
            evidence={"service": result.service, "clues": [clue.kind for clue in strong],
                      "saved_on": result.saved_on},
        ))
    elif weak:
        clue = weak[0]
        result.findings.append(Finding(
            tool="service",
            severity=Severity.INFO,
            title=f"Possibly shared through {clue.service}",
            detail=(
                f"{clue.text} This only fits a pattern; other apps and cameras can give the same size. "
                "If it was shared, its metadata and many editing traces are gone."
            ),
            evidence={"service": clue.service, "long_side": long_side},
        ))
    return result
