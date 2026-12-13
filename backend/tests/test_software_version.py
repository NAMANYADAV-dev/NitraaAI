"""
test_software_version.py  -  "Which iOS / iPadOS / Android version does the
photo say the phone ran?" (services/device/software_version.py).

WHAT IT CHECKS:
    1. iPhone / iPad photos with a plain "17.2.1" in Software give iOS /
       iPadOS, with the major version that endoflife.date and NVD use.
    2. Facts only, no guessing: an app's name ("Photos 9.0"), a camera app,
       a firmware code or an empty tag give None.
    3. Android counts only when the text says "Android <number>".
    4. Silly numbers ("99", "Android 400") are not believed, and leading
       zeros are cleaned ("07.01" -> "7.1").
    5. The kept raw text is cut short.
    Run with:   uv run pytest
"""

import pytest

from app.services.device.software_version import MAX_RAW, read_os_version


# --- 1. Apple: the camera writes the iOS version itself ---------------------
@pytest.mark.parametrize("model, software, os_name, version, major", [
    ("iPhone 15 Pro", "17.2.1", "ios", "17.2.1", "17"),
    ("iPhone XR", "18.1", "ios", "18.1", "18"),
    ("iPhone 17", "27", "ios", "27", "27"),
    ("iPhone SE (3rd generation)", "16.7.10", "ios", "16.7.10", "16"),
    ("iPad Air", "18.1", "ipados", "18.1", "18"),
    ("iPad Pro (11-inch)", "17.4", "ipados", "17.4", "17"),
])
def test_apple_versions_are_read(model, software, os_name, version, major):
    result = read_os_version("Apple", model, software)
    assert result is not None
    assert (result.os, result.version, result.major) == (os_name, version, major)
    assert result.raw == software
    assert result.source == "EXIF Software tag"


def test_apple_make_and_spaces_do_not_matter():
    result = read_os_version("  APPLE ", "iphone 12", "  17.0  ")
    assert result is not None
    assert (result.os, result.version) == ("ios", "17.0")


# --- 2. Facts only: anything that is not a plain version is ignored ---------
@pytest.mark.parametrize("software", [
    "Photos 9.0",                    # re-saved by Apple Photos
    "Snapseed 2.0",                  # an editing app
    "Adobe Photoshop 25.0 (Macintosh)",
    "17.2.1 (21C66)",                # extra text around the number
    "iOS 17.2.1",
    "",
    "   ",
])
def test_apple_app_names_give_nothing(software):
    assert read_os_version("Apple", "iPhone 15 Pro", software) is None


@pytest.mark.parametrize("model", ["MacBook Pro", "iPod touch", ""])
def test_other_apple_devices_give_nothing(model):
    assert read_os_version("Apple", model, "17.2.1") is None


@pytest.mark.parametrize("make, model, software", [
    ("OPPO", "CPH1809", "MediaTek Camera Application"),
    ("samsung", "SM-G991B", "G991BXXU5CVDD"),          # firmware code
    ("Google", "Pixel 8", "HDR+ 1.0.540104767zd"),
    ("Xiaomi", "M2101K6G", "17.2.1"),                  # a bare number is Apple-only
    (None, None, ""),                                  # empty
    (None, None, None),
])
def test_android_camera_apps_give_nothing(make, model, software):
    assert read_os_version(make, model, software) is None


# --- 3. Android: only when the text really says so -------------------------
@pytest.mark.parametrize("software, version, major", [
    ("Android 13", "13", "13"),
    ("android13", "13", "13"),
    ("Camera app on Android 12.1", "12.1", "12"),
    ("ANDROID 8.0.0", "8.0.0", "8"),
])
def test_android_versions_are_read(software, version, major):
    result = read_os_version("Xiaomi", "M2101K6G", software)
    assert result is not None
    assert (result.os, result.version, result.major) == ("android", version, major)


def test_android_text_works_without_make_or_model():
    result = read_os_version(None, None, "Android 14")
    assert result is not None and result.os == "android"


def test_apple_photo_saying_android_is_not_believed():
    """An Apple photo is read only the Apple way: plain number or nothing."""
    assert read_os_version("Apple", "iPhone 15", "Android 13") is None


# --- 4. Numbers that cannot be true ---------------------------------------
@pytest.mark.parametrize("make, model, software", [
    ("Apple", "iPhone 15", "99"),
    ("Apple", "iPhone 15", "0"),
    ("Apple", "iPhone 15", "123.1"),
    ("Xiaomi", "M2101", "Android 400"),
    ("Xiaomi", "M2101", "Android 0"),
    ("Xiaomi", "M2101", "Android13x"),               # not a clean number
])
def test_impossible_versions_are_ignored(make, model, software):
    assert read_os_version(make, model, software) is None


def test_leading_zeros_are_cleaned():
    result = read_os_version("Apple", "iPhone 8", "07.01")
    assert result is not None
    assert (result.version, result.major) == ("7.1", "7")


# --- 5. The raw text is kept short ----------------------------------------
def test_raw_text_is_cut():
    long_text = "Android 13 " + "x" * 500
    result = read_os_version("Xiaomi", "M2101", long_text)
    assert result is not None
    assert len(result.raw) == MAX_RAW
