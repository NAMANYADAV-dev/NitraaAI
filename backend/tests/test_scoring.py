"""
test_scoring.py  -  tests for the scoring engine (services/scoring.py).

WHAT IT CHECKS:
    1. The verdict rules:
         nothing / only info / only GPS          -> authentic
         one or several ELA hotspots (LOW)       -> authentic, never manipulated
         many small things from different tools  -> suspicious
         any MEDIUM                               -> suspicious
         MEDIUM editing evidence from 2 tools     -> manipulated
         any HIGH editing finding                 -> manipulated
         HIGH from a hidden-data tool / CRITICAL  -> malicious
    2. The score always sits inside its verdict's band, and never leaves 0-100.
    3. The same tool repeating itself counts less than different tools agreeing.
    4. Reasons: the deciding findings, strongest first, each once, at most 3.
    5. Score engine (Layer 3): the score comes from the combiner, the same
       with or without a ready-made combiner result; reliability never
       changes the verdict; section weights move the score but the band
       still holds it.

    Findings are made by hand here, so these tests check the RULES on their
    own, without running any image tool.
    Run with:   uv run pytest
"""

from app.schemas.analysis import Verdict
from app.schemas.finding import Finding, Severity
from app.services.combiner import combine
from app.services.scoring import BANDS, score_findings

INFO, LOW, MEDIUM, HIGH, CRITICAL = (
    Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL,
)


def f(tool: str, severity: Severity, title: str = "A finding") -> Finding:
    return Finding(tool=tool, severity=severity, title=title, detail="")


def ela_hotspots(n: int) -> list[Finding]:
    return [f("ela", LOW, f"Area with an unusual error level ({i})") for i in range(1, n + 1)]


# ------------------------------------------------------------------ authentic --
def test_nothing_found_is_authentic():
    for findings in ([], [f("metadata", INFO, "Taken with OPPO CPH2387")]):
        result = score_findings(findings)
        assert result.verdict == Verdict.AUTHENTIC
        assert result.risk_score == 0
        assert result.reasons == []
        assert "not proof" in result.summary


def test_gps_is_not_evidence():
    result = score_findings([f("metadata", LOW, "Photo contains its GPS location")])
    assert result.verdict == Verdict.AUTHENTIC
    assert result.risk_score == 0


def test_ela_hotspots_alone_never_make_it_manipulated():
    for n in (1, 3, 10):
        result = score_findings(ela_hotspots(n))
        assert result.verdict == Verdict.AUTHENTIC, n
        assert result.risk_score <= 24


# ----------------------------------------------------------------- suspicious --
def test_many_small_things_from_different_tools():
    result = score_findings([
        f("metadata", LOW, "No camera metadata found"),
        f("jpeg-quality", LOW, "Strongly compressed"),
        f("ela", LOW, "Area with an unusual error level"),
        f("metadata", LOW, "Saved again after it was taken"),
    ])
    assert result.verdict == Verdict.SUSPICIOUS
    assert len(result.reasons) == 3


def test_any_medium_is_suspicious():
    for tool in ("metadata", "digest", "strings", "hidden-pixels"):
        result = score_findings([f(tool, MEDIUM, "Something odd")])
        assert result.verdict == Verdict.SUSPICIOUS, tool
        assert result.reasons == ["Something odd"]


def test_two_mediums_from_the_same_editing_tool_stay_suspicious():
    # Not independent: one tool saying two things.
    result = score_findings([
        f("metadata", MEDIUM, "Saved by editing software: Adobe Photoshop"),
        f("metadata", MEDIUM, "Image size differs from the size in EXIF"),
    ])
    assert result.verdict == Verdict.SUSPICIOUS


def test_medium_editing_plus_medium_non_editing_stays_suspicious():
    # A wrong file extension is not evidence of EDITING the picture.
    result = score_findings([
        f("metadata", MEDIUM, "Saved by editing software: GIMP"),
        f("digest", MEDIUM, "Name says .png, but the file is really image/jpeg"),
    ])
    assert result.verdict == Verdict.SUSPICIOUS


# ---------------------------------------------------------------- manipulated --
def test_medium_editing_evidence_from_two_tools_is_manipulated():
    result = score_findings([
        f("metadata", MEDIUM, "Saved by editing software: Adobe Photoshop"),
        f("ela", MEDIUM, "Pasted area"),
    ])
    assert result.verdict == Verdict.MANIPULATED
    assert set(result.reasons) == {"Saved by editing software: Adobe Photoshop", "Pasted area"}


def test_gps_from_another_day_counts_as_editing_evidence():
    """GPS clock 2 days off the camera clock (MEDIUM) + a MEDIUM edit sign."""
    result = score_findings([
        f("gps", MEDIUM, "GPS time and camera time disagree"),
        f("metadata", MEDIUM, "Saved by editing software: Adobe Photoshop"),
    ])
    assert result.verdict == Verdict.MANIPULATED


def test_gps_clock_low_alone_stays_authentic():
    """A reused old GPS fix (LOW) on its own is not evidence of editing."""
    assert score_findings([f("gps", LOW, "GPS time and camera time disagree")]).verdict == Verdict.AUTHENTIC


def test_high_editing_finding_is_manipulated():
    result = score_findings([f("metadata", HIGH, "Thumbnail shows a different picture")])
    assert result.verdict == Verdict.MANIPULATED
    assert result.risk_score >= 60


# ------------------------------------------------------------------ malicious --
def test_code_hidden_is_malicious():
    result = score_findings([
        f("strings", HIGH, "Code or commands hidden inside the image"),
        f("strings", MEDIUM, "41 bytes hidden after the end of the image"),
    ])
    assert result.verdict == Verdict.MALICIOUS
    assert result.risk_score >= 80
    assert result.reasons[0] == "Code or commands hidden inside the image"


def test_any_critical_is_malicious():
    result = score_findings([f("payload", CRITICAL, "Executable hidden in the file")])
    assert result.verdict == Verdict.MALICIOUS


def test_malicious_beats_manipulated():
    result = score_findings([
        f("metadata", HIGH, "Thumbnail shows a different picture"),
        f("strings", HIGH, "Code or commands hidden inside the image"),
    ])
    assert result.verdict == Verdict.MALICIOUS


# ------------------------------------------------------------------- the score --
def test_score_stays_inside_its_verdict_band():
    cases = [
        [],
        ela_hotspots(10),
        [f("metadata", MEDIUM)],
        [f("metadata", MEDIUM), f("ela", MEDIUM)],
        [f("metadata", HIGH)],
        [f("strings", HIGH)],
        [f("x", CRITICAL)] * 20,                     # far past 100 points
        [f(f"tool{i}", HIGH) for i in range(10)],    # ten tools, all HIGH
    ]
    for findings in cases:
        result = score_findings(findings)
        low, high = BANDS[result.verdict]
        assert low <= result.risk_score <= high, (result.verdict, result.risk_score)
        assert 0 <= result.risk_score <= 100


def test_different_tools_agreeing_count_more_than_one_tool_repeating():
    same_tool = score_findings([f("metadata", LOW), f("metadata", LOW), f("metadata", LOW)])
    three_tools = score_findings([f("metadata", LOW), f("ela", LOW), f("jpeg-quality", LOW)])
    assert three_tools.risk_score > same_tool.risk_score


def test_more_evidence_never_lowers_the_score():
    base = [f("metadata", MEDIUM, "Saved by editing software: X")]
    more = base + [f("ela", LOW, "Area with an unusual error level")]
    assert score_findings(more).risk_score >= score_findings(base).risk_score


# --------------------------------------------------------------------- reasons --
def test_reasons_are_unique_strongest_first_and_capped():
    result = score_findings([
        f("metadata", MEDIUM, "Medium one"),
        f("digest", MEDIUM, "Medium two"),
        f("strings", MEDIUM, "Medium three"),
        f("hidden-pixels", MEDIUM, "Medium four"),
        f("strings", MEDIUM, "Medium three"),   # same title again
    ])
    assert len(result.reasons) == 3
    assert len(set(result.reasons)) == 3


# ------------------------------------------------- score engine (Layer 3) --
def test_ready_made_combiner_result_gives_the_same_answer():
    findings = [f("metadata", MEDIUM, "Odd maker notes"), f("ela", LOW), f("noise", HIGH, "Noise mismatch")]
    assert score_findings(findings, combine(findings)) == score_findings(findings)


def test_low_reliability_never_changes_verdict_or_score():
    findings = [f("ela", HIGH, "Pasted area")]
    shared = findings + [
        Finding(tool="jpeg-quality", severity=INFO, title="Last saved at JPEG quality 40", detail="",
                evidence={"quality": 40}),
        Finding(tool="service", severity=INFO, title="Shared through WhatsApp", detail="",
                evidence={"service": "WhatsApp", "clues": ["filename"]}),
    ]
    assert score_findings(shared) == score_findings(findings)


def test_section_weights_move_the_score_inside_the_band():
    findings = [f("ela", MEDIUM, "Bright area")]               # suspicious, 33
    plain = score_findings(findings)
    heavier = score_findings(findings, combine(findings, weights={"edits": 2.0}))
    assert plain.verdict == heavier.verdict == Verdict.SUSPICIOUS
    assert heavier.risk_score > plain.risk_score
    low, high = BANDS[Verdict.SUSPICIOUS]
    assert low <= heavier.risk_score <= high
