"""
test_sections.py  -  tests for score engine Layer 1 (services/sections.py).

WHAT IT CHECKS:
    1. Every section is always there, in a fixed order; "Other" only when
       an unknown tool has evidence.
    2. Each finding lands in its tool's section; planned tools already map
       to their future section; device facts belong to no section.
    3. NOTHING CHANGES: the sections' points add up to exactly today's
       scoring.py total, for many mixes of findings (the key test).
    4. Same maths as today inside a section: INFO / GPS privacy note give 0,
       a repeating tool counts half each time, the curve stays in 0-100.
    5. Coverage: tools that ran / tools built; None when unknown.
    6. Reasons: strongest first, each once, at most 3.

    Findings are made by hand, so no image tool runs.
    Run with:   uv run pytest
"""

import itertools
import random

import pytest

from app.schemas.finding import Finding, Severity
from app.services import scoring
from app.services.sections import (
    OTHER,
    PLANNED_TOOLS,
    SECTIONS,
    score_sections,
    section_of,
)

INFO, LOW, MEDIUM, HIGH, CRITICAL = (
    Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL,
)
ORDER = ["file_metadata", "location", "provenance", "edits", "hidden_data", "steganography", "lookups"]
BUILT_TOOLS = [tool for _, tools in SECTIONS.values() for tool in tools]


def f(tool: str, severity: Severity, title: str = "A finding") -> Finding:
    return Finding(tool=tool, severity=severity, title=title, detail="")


def by_id(findings: list[Finding], ran=None) -> dict:
    return {s.id: s for s in score_sections(findings, ran)}


def today_points(findings: list[Finding]) -> float:
    return scoring._points([x for x in findings if scoring.is_evidence(x)])


# ----------------------------------------------------------------- the shape --
def test_every_section_is_there_in_order_even_with_nothing_found():
    sections = score_sections([])
    assert [s.id for s in sections] == ORDER
    assert all(s.score == 0 and s.points == 0 and s.reasons == [] for s in sections)


def test_other_appears_only_when_an_unknown_tool_has_evidence():
    assert OTHER not in by_id([f("brand-new-tool", INFO)])
    other = by_id([f("brand-new-tool", MEDIUM, "New thing")])[OTHER]
    assert other.score > 0 and other.reasons == ["New thing"]
    assert [s.id for s in score_sections([f("brand-new-tool", LOW)])][-1] == OTHER


def test_every_tool_is_in_exactly_one_section():
    assert len(BUILT_TOOLS) == len(set(BUILT_TOOLS))
    assert not set(BUILT_TOOLS) & set(PLANNED_TOOLS)


# ---------------------------------------------------------------- the mapping --
@pytest.mark.parametrize("tool, section", [
    ("digest", "file_metadata"), ("metadata", "file_metadata"), ("jpeg-quality", "file_metadata"),
    ("gps", "location"), ("ocr", "location"),
    ("c2pa", "provenance"), ("service", "provenance"),
    ("ela", "edits"), ("thumbnail", "edits"), ("noise", "edits"), ("copy-move", "edits"),
    ("jpeg-ghost", "edits"), ("histogram", "edits"), ("gradient", "edits"), ("pca", "edits"),
    ("strings", "hidden_data"), ("hidden-pixels", "hidden_data"),
    ("stego", "steganography"),
    # planned tools already know their section
    ("timeline", "file_metadata"), ("cfa", "edits"), ("stego-pixel", "steganography"),  # built 2026-12-16
    ("stego-frequency", "steganography"), ("stego-payload", "steganography"), ("stego-metadata", "steganography"),
    ("virustotal", "lookups"), ("reverse-search", "lookups"),
    # unknown -> other, device facts -> no section
    ("brand-new-tool", OTHER), ("device", None),
])
def test_section_of(tool, section):
    assert section_of(tool) == section


def test_findings_land_in_their_own_section_only():
    s = by_id([f("copy-move", HIGH, "Pasted region"), f("stego", MEDIUM, "Hidden bits")])
    assert s["edits"].reasons == ["Pasted region"]
    assert s["steganography"].reasons == ["Hidden bits"]
    assert s["hidden_data"].score == 0 and s["file_metadata"].score == 0


def test_device_facts_score_nowhere():
    sections = score_sections([f("device", INFO, "Photo date is before the phone came out")])
    assert all(s.points == 0 and s.evidence_count == 0 for s in sections)


# ------------------------------------------------- nothing changes (key test) --
def test_sections_add_up_to_todays_points_on_a_real_mix():
    findings = [
        f("ela", LOW), f("ela", LOW), f("ela", MEDIUM), f("metadata", MEDIUM), f("metadata", HIGH),
        f("gps", INFO, "Photo contains its GPS location"), f("gps", MEDIUM), f("strings", CRITICAL),
        f("stego", HIGH), f("c2pa", MEDIUM), f("brand-new-tool", LOW), f("device", INFO),
    ]
    total = sum(s.points for s in score_sections(findings))
    assert total == pytest.approx(today_points(findings), abs=0.01)


def test_sections_add_up_to_todays_points_on_random_mixes():
    rng = random.Random(7)
    tools = BUILT_TOOLS + ["brand-new-tool", "device"]
    severities = [LOW, MEDIUM, HIGH, CRITICAL]   # device / views only ever send INFO
    for _ in range(300):
        findings = [
            f(tool, INFO if tool in ("device", "gradient", "pca", "ocr", "service") else rng.choice(severities))
            for tool in rng.choices(tools, k=rng.randint(0, 15))
        ]
        total = sum(s.points for s in score_sections(findings))
        assert total == pytest.approx(today_points(findings), abs=0.01)


def test_one_section_alone_gets_the_same_score_as_today():
    findings = [f("copy-move", HIGH), f("noise", MEDIUM), f("ela", LOW)]
    raw_today = round(100 * (1 - __import__("math").exp(-today_points(findings) / scoring.CURVE)))
    assert by_id(findings)["edits"].score == raw_today


# ------------------------------------------------------- same maths as today --
def test_info_and_gps_privacy_note_give_nothing():
    s = by_id([f("metadata", INFO), f("gps", LOW, "Photo contains its GPS location (privacy)")])
    assert s["file_metadata"].points == 0 and s["location"].points == 0
    assert s["location"].reasons == []


def test_a_repeating_tool_counts_half_each_time():
    one_tool = by_id([f("ela", MEDIUM)] * 3)["edits"].points           # 20 + 10 + 5
    three_tools = by_id([f("ela", MEDIUM), f("noise", MEDIUM), f("histogram", MEDIUM)])["edits"].points
    assert one_tool == pytest.approx(35)
    assert three_tools == pytest.approx(60)


@pytest.mark.parametrize("n", [0, 1, 5, 50])
def test_score_stays_in_0_to_100(n):
    s = by_id([f(tool, CRITICAL) for tool, _ in itertools.product(SECTIONS["edits"][1], range(n))])
    assert 0 <= s["edits"].score <= 100


# ------------------------------------------------------------------- coverage --
def test_coverage_is_unknown_without_ran():
    assert all(s.coverage is None for s in score_sections([]))


def test_coverage_counts_tools_that_ran():
    s = by_id([], ran=["digest", "metadata", "ela", "noise", "stego", "device", "brand-new-tool"])
    assert s["file_metadata"].coverage == pytest.approx(2 / 3, abs=0.001)
    assert s["file_metadata"].tools_ran == ["digest", "metadata"]
    assert s["edits"].coverage == pytest.approx(2 / 8, abs=0.001)
    assert s["steganography"].coverage == pytest.approx(1 / 7, abs=0.001)   # only stego of 7 ran
    assert s["hidden_data"].coverage == 0
    assert s["edits"].tools_total == 8


def test_a_section_with_no_built_tool_has_no_coverage():
    lookups = by_id([], ran=BUILT_TOOLS)["lookups"]
    assert lookups.coverage is None and lookups.tools_total == 0


def test_planned_tools_do_not_count_in_coverage_yet():
    s = by_id([], ran=["ela", "noise", "cfa"])                         # cfa: still planned
    assert s["edits"].coverage == pytest.approx(2 / 8, abs=0.001)
    assert s["edits"].tools_total == 8
    s = by_id([], ran=["stego", "stego-pixel", "stego-metadata"])       # stego-metadata: built 2026-12-17
    assert s["steganography"].coverage == pytest.approx(3 / 7, abs=0.001)
    assert s["steganography"].tools_total == 7


# -------------------------------------------------------------------- reasons --
def test_reasons_strongest_first_each_once_at_most_three():
    findings = [
        f("ela", LOW, "Low one"), f("noise", HIGH, "High one"), f("copy-move", MEDIUM, "Medium one"),
        f("histogram", MEDIUM, "Medium one"), f("jpeg-ghost", CRITICAL, "Critical one"),
    ]
    edits = by_id(findings)["edits"]
    assert edits.reasons == ["Critical one", "High one", "Medium one"]
    assert edits.evidence_count == 5
