"""
software_version.py  -  Phase 5c: which phone software (iOS / iPadOS /
Android) version the photo's OWN metadata says the phone was running.

WHAT IT DOES:
    `read_os_version("Apple", "iPhone 15 Pro", "17.2.1")` returns
        OsVersion(os="ios", version="17.2.1", major="17", ...)
    Later files use it to ask endoflife.date "is iOS 17 still getting
    updates?" and NVD "which known security bugs does iOS 17.2.1 have?".

FACTS ONLY, NO GUESSING (the user's rule, 2026-12-13):
    We only read what is WRITTEN in the file. If the version is not there,
    the answer is None ("not in the photo") - we never guess it from the
    phone model or the photo date.

WHERE THE VERSION COMES FROM:
    - iPhone / iPad: the camera writes the iOS version itself into the
      EXIF "Software" tag, e.g. "17.2.1" or "18.1". If an app re-saved the
      photo, the tag holds the app instead ("Photos 9.0", "Snapseed 2.0",
      "Adobe Photoshop ..."), so we accept ONLY a plain version number.
    - Android: most phones write the CAMERA APP there, not Android
      ("MediaTek Camera Application", "HDR+ 1.0.540104767zd",
      "G991BXXU5CVDD"). Only when the text really says "Android 13" (some
      phones and apps do) do we take it.
    Anything else -> None.

TRUST:
    Like all metadata, the Software tag can be changed by anyone. We show
    the result as "the photo says", never as proof of what the phone ran.
    The text comes from an uploaded file, so it is only matched against
    strict patterns here and never sent anywhere as-is.
"""

import re
from typing import Literal

from pydantic import BaseModel

OsName = Literal["ios", "ipados", "android"]   # = endoflife.date product names

# Sensible ranges, so "Software: 99" or "Android 400" is not believed.
# (iOS numbers jumped from 18 to 26 in 2025, so leave room above.)
MAX_APPLE_MAJOR = 40
MAX_ANDROID_MAJOR = 30
MAX_RAW = 80                     # longest Software text we keep for display

# "17", "17.2" or "17.2.1" and NOTHING else around it.
_APPLE_VERSION = re.compile(r"^(\d{1,2})(?:\.(\d{1,2}))?(?:\.(\d{1,2}))?$")
# "Android 13", "android13", "Android 12.1" anywhere in the text. The number
# must end there: "Android13x" or "Android 130" are not read as 13.
_ANDROID_VERSION = re.compile(
    r"\bandroid\s?(\d{1,2})(?:\.(\d{1,2}))?(?:\.(\d{1,2}))?(?!\w)", re.IGNORECASE
)


class OsVersion(BaseModel):
    """The phone software version written in the photo."""

    os: OsName                   # "ios", "ipados" or "android"
    version: str                 # "17.2.1" (as written, cleaned)
    major: str                   # "17"  -> the endoflife.date release name
    raw: str                     # the Software tag as found (cut short)
    source: str = "EXIF Software tag"


def _join(parts: tuple[str | None, ...]) -> str:
    """("17", "2", None) -> "17.2"; leading zeros dropped ("07" -> "7")."""
    return ".".join(str(int(part)) for part in parts if part is not None)


def _apple_os(model: str) -> OsName | None:
    """Which Apple system the device runs: iPhone -> iOS, iPad -> iPadOS."""
    name = model.strip().lower()
    if name.startswith("iphone"):
        return "ios"
    if name.startswith("ipad"):
        return "ipados"
    return None                  # Mac, iPod, unknown: not looked up


def read_os_version(
    make: str | None, model: str | None, software: str | None
) -> OsVersion | None:
    """The iOS / iPadOS / Android version the photo states, or None."""
    if not software:
        return None
    text = software.strip()
    raw = text[:MAX_RAW]

    # --- Apple: a plain "17.2.1" in Software, from an iPhone or iPad ---
    if make and model and make.strip().lower() == "apple":
        os_name = _apple_os(model)
        match = _APPLE_VERSION.match(text)
        if os_name and match:
            parts = match.groups()
            major = int(parts[0])
            if 1 <= major <= MAX_APPLE_MAJOR:
                return OsVersion(os=os_name, version=_join(parts), major=str(major), raw=raw)
        return None              # an app's name, or a version we don't trust

    # --- Android: only when the text itself says "Android <number>" ---
    match = _ANDROID_VERSION.search(text)
    if match:
        parts = match.groups()
        major = int(parts[0])
        if 1 <= major <= MAX_ANDROID_MAJOR:
            return OsVersion(os="android", version=_join(parts), major=str(major), raw=raw)
    return None
