"""
date_check.py  -  "Photo taken before this phone came out?"

WHAT IT DOES:
    `check_photo_date(taken_at, device)` compares the photo's EXIF date
    with the phone's launch date from the phone lookup. If the photo claims
    to be clearly OLDER than the phone, the date (or the camera name) in the
    metadata is probably not true: it was set by hand, by an app, or copied
    from another photo.

WHY ONLY "INFO":
    The launch date is an AI answer from its own knowledge (no web search),
    so it can be wrong. AI answers never change the risk score in NetraAI,
    so this finding is shown with its reason but scores 0 points.

WHEN IT STAYS QUIET:
    - no photo date, no launch date, or the AI was not sure (low confidence)
    - the photo is less than GRACE_DAYS before the launch: phones are tested
      and reviewed for weeks before they go on sale, and a launch given
      only as "2018" or "2018-07" is read as its first day.
"""

import datetime as dt
import re

from app.schemas.finding import Finding, Severity
from app.services.device.phone_lookup import DeviceInfo

GRACE_DAYS = 60

_LAUNCH = re.compile(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$")
_TAKEN = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def _launch_start(text: str) -> dt.date | None:
    """"2018" -> 2018-01-01, "2018-07" -> 2018-07-01, "2018-07-10" -> itself."""
    match = _LAUNCH.match(text.strip())
    if not match:
        return None
    year, month, day = match.groups()
    try:
        return dt.date(int(year), int(month or 1), int(day or 1))
    except ValueError:
        return None


def _taken_day(text: str) -> dt.date | None:
    """"2017-03-01 10:20:00 +05:30" -> 2017-03-01 (the camera's own day)."""
    match = _TAKEN.match(text.strip())
    if not match:
        return None
    try:
        return dt.date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def check_photo_date(taken_at: str | None, device: DeviceInfo | None) -> list[Finding]:
    """One INFO finding if the photo is clearly older than the phone, else []."""
    if not taken_at or device is None or device.status != "found":
        return []
    if not device.launch_date or device.confidence == "low":
        return []
    launch = _launch_start(device.launch_date)
    taken = _taken_day(taken_at)
    if launch is None or taken is None:
        return []
    gap = (launch - taken).days
    if gap <= GRACE_DAYS:
        return []

    name = device.device_name or " ".join(part for part in (device.make, device.model) if part)
    return [Finding(
        tool="device",
        severity=Severity.INFO,
        title=f"Photo date is before the {name} came out"[:120],
        detail=(
            f"The photo says it was taken on {taken.isoformat()}, but the {name} first came out in "
            f"{device.launch_date}, about {gap // 30} months later. So the date or the camera name in the "
            "metadata is probably not true: set by hand, changed by an app, or copied from another photo. "
            "The launch date is an AI answer and can be wrong, so this does not change the score."
        ),
        evidence={"taken_on": taken.isoformat(), "launch_date": device.launch_date, "days_before_launch": gap},
    )]
