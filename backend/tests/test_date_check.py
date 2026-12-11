"""
test_date_check.py  -  "Photo date is before the phone came out"
(services/device/date_check.py).

WHAT IT CHECKS:
    1. A photo clearly older than the phone gives ONE info finding (0 points).
    2. It stays quiet within the grace period, with no date, an unsure AI,
       no answer, or dates it cannot read.
    3. "2018" and "2018-07" launches are read as their first day.
    Run with:   uv run pytest
"""

import pytest

from app.schemas.finding import Severity
from app.services.device.date_check import GRACE_DAYS, check_photo_date
from app.services.device.phone_lookup import DeviceInfo
from app.services.scoring import score_findings


def phone(launch="2018-07", confidence="high", status="found", name="OPPO A5") -> DeviceInfo:
    return DeviceInfo(status=status, make="OPPO", model="CPH1809", device_name=name,
                      launch_date=launch, confidence=confidence)


def test_photo_before_launch_is_flagged():
    findings = check_photo_date("2017-03-01 10:20:00 +05:30", phone())
    assert len(findings) == 1
    finding = findings[0]
    assert finding.tool == "device"
    assert finding.severity == Severity.INFO
    assert finding.title == "Photo date is before the OPPO A5 came out"
    assert finding.evidence["taken_on"] == "2017-03-01"
    assert finding.evidence["launch_date"] == "2018-07"
    assert finding.evidence["days_before_launch"] == 487
    assert "AI answer" in finding.detail


def test_it_never_changes_the_score():
    findings = check_photo_date("2010-01-01 00:00:00", phone())
    assert score_findings(findings).risk_score == 0


@pytest.mark.parametrize("taken", [
    "2018-07-20 09:00:00",          # after launch
    "2018-06-15 09:00:00",          # a few weeks before: review units
    "2025-01-01 00:00:00",
])
def test_normal_dates_are_quiet(taken):
    assert check_photo_date(taken, phone()) == []


def test_grace_period_edge():
    # Launch 2018-07-01: exactly GRACE_DAYS before is quiet, one more day is not.
    assert check_photo_date("2018-05-02 12:00:00", phone()) == []          # 60 days
    assert len(check_photo_date("2018-05-01 12:00:00", phone())) == 1     # 61 days
    assert GRACE_DAYS == 60


@pytest.mark.parametrize("launch, taken, flagged", [
    ("2018", "2017-11-02 00:00:00", False),       # 60 days before 2018-01-01: quiet
    ("2018", "2017-10-01 00:00:00", True),
    ("2018-07-10", "2018-05-10 00:00:00", True),  # 61 days
    ("2018-07-10", "2018-05-12 00:00:00", False),
])
def test_launch_precision(launch, taken, flagged):
    assert bool(check_photo_date(taken, phone(launch=launch))) is flagged


@pytest.mark.parametrize("taken, device", [
    (None, phone()),                                  # no photo date
    ("2010-01-01 00:00:00", None),                    # no lookup
    ("2010-01-01 00:00:00", phone(confidence="low")), # AI not sure
    ("2010-01-01 00:00:00", phone(status="unknown")),
    ("2010-01-01 00:00:00", phone(status="disabled", launch=None, name=None)),
    ("2010-01-01 00:00:00", phone(launch=None)),
    ("2010-01-01 00:00:00", phone(launch="July 2018")),   # not our format
    ("2010-01-01 00:00:00", phone(launch="2018-13")),     # no such month
    ("not a date", phone()),
    ("0000:00:00 00:00:00", phone()),                    # empty camera clock
])
def test_quiet_without_a_usable_answer(taken, device):
    assert check_photo_date(taken, device) == []


def test_name_falls_back_to_make_and_model():
    findings = check_photo_date("2010-01-01 00:00:00", phone(name=None))
    assert findings[0].title == "Photo date is before the OPPO CPH1809 came out"
