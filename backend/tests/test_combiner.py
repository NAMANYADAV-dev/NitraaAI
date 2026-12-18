"""
test_combiner.py  -  tests for score engine Layer 2 (services/combiner.py).

WHAT IT CHECKS:
    1. NOTHING CHANGES: with every weight at 1.0 the combined points and
       score are exactly today's scoring.py points and raw score (key test).
    2. Weights: a weight of 2 doubles that section's share; 0 removes it.
    3. Reliability: JPEG quality and "shared through" cut it, with a note
       each; it never drops below the floor.
    4. Coverage over all sections; None when `ran` is unknown.
    5. Agreement: nothing flagged or 2+ flagged -> 1.0, one alone -> 0.6.
    6. Confidence: geometric mean -> High / Medium / Low; unknown coverage
       is left out.
    7. The same-region boost hook adds nothing yet.

    Findings are made by hand, so no image tool runs.
    Run with:   .venv/Scripts/python.exe -m pytest tests/test_combiner.py
"""

import math
import random

import pytest

from app.schemas.finding import Finding, Severity
from app.services import combiner, scoring
from app.services.combiner import Confidence, combine
from app.services.sections import SECTIONS

INFO, LOW, MEDIUM, HIGH, CRITICAL = (
    Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL,
)
BUILT_TOOLS = [tool for _, tools in SECTIONS.values() for tool in tools]
VIEW_TOOLS = ("device", "gradient", "pca", "ocr", "service")  # INFO only


def f(tool: str, severity: Severity, title: str = "A finding", evidence: dict | None = None) -> Finding:
    return Finding(tool=tool, severity=severity, title=title, detail="", evidence=evidence)


def today_points(findings: list[Finding]) -> float:
    return scoring._points([x for x in findings if scoring.is_evidence(x)])


def today_raw_score(findings: list[Finding]) -> int:
    return round(100 * (1 - math.exp(-today_points(findings) / scoring.CURVE)))


def quality(q: int) -> Finding:
    return f("jpeg-quality", INFO, f"Last saved at JPEG quality {q}", {"quality": q})


SHARED = f("service", INFO, "Shared through WhatsApp", {"service": "WhatsApp", "clues": ["filename"]})
MAYBE_SHARED = f("service", INFO, "Possibly shared through Instagram", {"service": "Instagram", "long_side": 1080})


# ------------------------------------------------- nothing changes (key test) --
def test_combined_points_and_score_are_todays_on_random_mixes():
    rng = random.Random(11)
    tools = BUILT_TOOLS + ["brand-new-tool", "device"]
    for _ in range(300):
        findings = [
            f(tool, INFO if tool in VIEW_TOOLS else rng.choice([LOW, MEDIUM, HIGH, CRITICAL]))
            for tool in rng.choices(tools, k=rng.randint(0, 15))
        ]
        result = combine(findings)
        assert result.points == pytest.approx(today_points(findings), abs=0.01)
        assert result.score == today_raw_score(findings)


def test_all_weights_are_one_by_default():
    assert set(combine([]).weights.values()) == {1.0}


def test_nothing_found_scores_zero():
    result = combine([])
    assert result.points == 0 and result.score == 0


# -------------------------------------------------------------------- weights --
def test_weight_two_doubles_a_section_and_zero_removes_it():
    findings = [f("ela", MEDIUM), f("strings", HIGH)]
    base = combine(findings)
    edits = next(s.points for s in base.sections if s.id == "edits")
    assert combine(findings, weights={"edits": 2}).points == pytest.approx(base.points + edits)
    assert combine(findings, weights={"edits": 0}).points == pytest.approx(base.points - edits)


# ---------------------------------------------------------------- reliability --
@pytest.mark.parametrize("q, expected", [(95, 1.0), (90, 1.0), (70, 0.75), (50, 0.5), (30, 0.5)])
def test_jpeg_quality_cuts_reliability_in_a_straight_line(q, expected):
    assert combine([quality(q)]).reliability == pytest.approx(expected)


def test_custom_tables_use_the_nearest_quality():
    finding = f("jpeg-quality", INFO, "Custom compression tables (close to quality 70)",
                {"nearest_quality": 70, "average_difference": 3.1})
    assert combine([finding]).reliability == pytest.approx(0.75)


def test_no_jpeg_and_no_service_means_full_reliability():
    result = combine([f("ela", LOW)])
    assert result.reliability == 1.0 and result.reliability_notes == []


def test_shared_and_possibly_shared():
    assert combine([SHARED]).reliability == pytest.approx(0.6)
    assert combine([MAYBE_SHARED]).reliability == pytest.approx(0.85)


def test_cuts_multiply_with_a_note_each_and_never_pass_the_floor():
    result = combine([quality(70), SHARED])
    assert result.reliability == pytest.approx(0.45)
    assert len(result.reliability_notes) == 2
    assert combine([quality(20), SHARED]).reliability == combiner.MIN_RELIABILITY


def test_reliability_does_not_change_the_score():
    findings = [f("ela", HIGH)]
    assert combine(findings + [quality(40), SHARED]).score == combine(findings).score


# ------------------------------------------------------------------- coverage --
def test_coverage_is_unknown_without_ran():
    assert combine([]).coverage is None


def test_coverage_counts_built_tools_over_all_sections():
    assert combine([], ran=BUILT_TOOLS).coverage == 1.0
    half = BUILT_TOOLS[: len(BUILT_TOOLS) // 2]
    assert combine([], ran=half).coverage == pytest.approx(len(half) / len(BUILT_TOOLS), abs=0.001)
    assert combine([], ran=["device"]).coverage == 0.0


# ------------------------------------------------------------------ agreement --
def test_agreement():
    assert combine([]).agreement == 1.0                                      # nothing flagged
    assert combine([f("ela", LOW)]).agreement == 1.0                         # below the flag line
    assert combine([f("ela", HIGH)]).agreement == combiner.LONE_FLAG_AGREEMENT  # alone
    assert combine([f("ela", HIGH), f("metadata", HIGH)]).agreement == 1.0   # backed up


# ----------------------------------------------------------------- confidence --
def test_full_coverage_reliable_file_and_agreement_is_high():
    result = combine([], ran=BUILT_TOOLS)
    assert result.confidence == 1.0 and result.confidence_level is Confidence.HIGH


def test_confidence_is_the_geometric_mean():
    value, _ = combiner.confidence(1.0, 0.5, 0.6)
    assert value == pytest.approx((1.0 * 0.5 * 0.6) ** (1 / 3), abs=0.001)


def test_one_weak_number_pulls_confidence_down():
    # Every tool ran and the sections agree, but a WhatsApp copy at quality 50.
    result = combine([quality(50), SHARED], ran=BUILT_TOOLS)
    assert result.reliability == pytest.approx(0.3)
    assert result.confidence_level is Confidence.MEDIUM


def test_levels():
    assert combiner.confidence(0.9)[1] is Confidence.HIGH
    assert combiner.confidence(0.8)[1] is Confidence.MEDIUM   # below the 0.85 line
    assert combiner.confidence(0.6)[1] is Confidence.MEDIUM
    assert combiner.confidence(0.4)[1] is Confidence.LOW
    assert combiner.confidence(0.0)[1] is Confidence.LOW


def test_unknown_coverage_is_left_out():
    assert combiner.confidence(None, 0.64, 1.0)[0] == pytest.approx(0.8)


# ---------------------------------------------------------------------- hooks --
def region(tools: list[str], peak: float = 1.0):
    from app.services.forensics.heatmap import HeatmapRegion
    return HeatmapRegion(x=0.5, y=0.5, left=0.4, top=0.4, width=0.2, height=0.2,
                         area_share=0.04, peak=peak, tools=tools, agreeing=len(tools))


def test_no_regions_no_boost():
    findings = [f("ela", LOW), f("noise", LOW)]
    assert combiner.region_boost(findings) == (0.0, None)
    assert combine(findings).region_boost == 0.0
    assert combine(findings).points == pytest.approx(today_points(findings))   # exactly as before


def test_two_tools_with_findings_on_one_spot_get_a_boost():
    findings = [f("ela", LOW), f("noise", LOW)]
    plain = combine(findings)
    boosted = combine(findings, regions=[region(["ela", "noise"])])
    assert boosted.region_boost == combiner.BOOST_PER_TOOL
    assert boosted.points == pytest.approx(plain.points + combiner.BOOST_PER_TOOL)
    assert boosted.region_boost_note == "ELA and noise point at the same area of the picture"


def test_a_spot_without_findings_behind_it_adds_nothing():
    """Grids can agree where no tool made a finding: that alone never scores."""
    findings = [f("ela", LOW), f("noise", INFO)]         # noise has no evidence
    assert combine(findings, regions=[region(["ela", "noise"])]).region_boost == 0.0
    assert combine([], regions=[region(["ela", "noise", "jpeg-ghost"])]).region_boost == 0.0


def test_boost_grows_with_tools_and_peak_and_is_capped():
    findings = [f("ela", LOW), f("noise", LOW), f("jpeg-ghost", MEDIUM), f("copy-move", HIGH)]
    assert combiner.region_boost(findings, [region(["ela", "noise"], peak=0.5)])[0] == pytest.approx(5.0)
    assert combiner.region_boost(findings, [region(["ela", "noise", "jpeg-ghost"])])[0] == pytest.approx(20.0)
    four = combiner.region_boost(findings, [region(["ela", "noise", "jpeg-ghost", "copy-move"])])[0]
    assert four == combiner.MAX_BOOST                    # 30 capped to 20
    two_regions = [region(["ela", "noise"]), region(["noise", "jpeg-ghost"])]
    points, note = combiner.region_boost(findings, two_regions)
    assert points == pytest.approx(15.0)                 # 10 + 10 x 0.5
    assert note.endswith("(and 1 more area)")


def test_boost_can_make_suspicious_but_never_manipulated():
    """Two LOW hints on the same spot: authentic -> suspicious. Still no
    'manipulated': that needs scoring.py's rules (HIGH, or MEDIUM x2)."""
    findings = [f("ela", LOW), f("noise", LOW)]
    assert scoring.score_findings(findings, combine(findings)).verdict.value == "authentic"
    boosted = scoring.score_findings(findings, combine(findings, regions=[region(["ela", "noise"])]))
    assert boosted.verdict.value == "suspicious"
    many = [f("ela", LOW), f("noise", LOW), f("jpeg-ghost", LOW), f("copy-move", LOW)]
    biggest = combine(many, regions=[region(["ela", "noise", "jpeg-ghost", "copy-move"])])
    assert scoring.score_findings(many, biggest).verdict.value == "suspicious"


def test_high_needs_reliability_of_about_0_61():
    # Every tool ran, sections agree: confidence = cube root of reliability.
    assert combine([quality(60)], ran=BUILT_TOOLS).confidence_level is Confidence.HIGH    # 0.625 -> 0.855
    assert combine([quality(59)], ran=BUILT_TOOLS).confidence_level is Confidence.MEDIUM  # 0.6125 -> 0.849
    assert combine([SHARED], ran=BUILT_TOOLS).confidence_level is Confidence.MEDIUM       # 0.6 -> 0.843
