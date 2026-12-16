"""
sections.py  -  score engine, Layer 1: one Σ score per section.

WHAT IT DOES:
    `score_sections(findings, ran)` puts every finding into the section of
    the tool that made it, and gives each section:
        score      0-100   how worried this section alone is
        points             the raw points behind that score
        coverage   0-1     how many of the section's tools could run
        reasons            its strongest findings, in plain words

    The seven sections (the blue Σ boxes in docs/architecture.html):
        file_metadata   Digest, Metadata, JPEG quality (+ planned timeline)
        location        GPS, OCR
        provenance      C2PA, service traces
        edits           ELA, thumbnail, noise, copy-move, JPEG ghosts,
                        histogram, gradient, PCA (+ planned CFA ...)
        hidden_data     Strings (with payload scan + trailer), hidden pixels
        steganography   stego, stego-pixel, stego-statistical, stego-structure,
                        stego-frequency (+ the other planned stego engines)
        lookups         planned: VirusTotal, in-app reverse search
    plus "other" for a tool no section knows yet, so its evidence is never
    lost; it appears only when it has findings.

WHY NOTHING CHANGES TODAY (on purpose):
    The maths is exactly today's scoring.py maths, only split by section:
    the same points per severity, the same half-as-much decay inside one
    tool, the same curve. Every tool sits in exactly ONE section, so adding
    up every section's points gives exactly today's total. The verdict is
    still made by scoring.py. Weights per tool are 1.0 until they are tuned
    on labelled test images (PLAN.md, score engine step 5): no guessed
    weights.

COVERAGE:
    A tool that ran and found nothing leaves no finding, so findings alone
    cannot tell "clean" from "did not run". The caller passes `ran`, the
    names of the tools that ran. coverage = tools that ran / tools built in
    that section. Without `ran`, coverage is None (unknown). Planned tools
    are not counted until they are built (moved from PLANNED_TOOLS into
    SECTIONS).

NEVER SCORED:
    Views and descriptions (gradient, PCA, OCR, service traces, device
    facts) only ever give INFO findings, and INFO gives 0 points, so they
    add nothing. They still sit in their section, for coverage and for the
    report.
"""

import math
from collections import defaultdict
from collections.abc import Iterable

from pydantic import BaseModel, Field

from app.schemas.finding import Finding
from app.services.points import CURVE, DECAY, POINTS, is_evidence

# Section id -> (name shown to people, tools built today).
SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "file_metadata": ("File & metadata", ("digest", "metadata", "jpeg-quality")),
    "location": ("Location", ("gps", "ocr")),
    "provenance": ("Provenance", ("c2pa", "service")),
    "edits": ("Edit detection", (
        "ela", "thumbnail", "noise", "copy-move", "jpeg-ghost", "histogram", "gradient", "pca",
    )),
    "hidden_data": ("Hidden data", ("strings", "hidden-pixels")),
    "steganography": ("Steganography", (
        "stego", "stego-pixel", "stego-statistical", "stego-structure", "stego-frequency",
    )),
    "lookups": ("Lookups", ()),
}

# Planned tools (PLAN.md phases 7-9 and the steganography upgrade), so their
# findings land in the right section the day they are built. Not counted in
# coverage until they move into SECTIONS.
PLANNED_TOOLS: dict[str, str] = {
    "timeline": "file_metadata",
    "quality": "edits",
    "cfa": "edits",
    "splicing": "edits",
    "stego-metadata": "steganography",
    "stego-payload": "steganography",
    "virustotal": "lookups",
    "reverse-search": "lookups",
}

# Tools that are not a forensic check at all (device facts are
# descriptions). They give INFO only and belong to no section.
NO_SECTION = {"device"}

OTHER = "other"
OTHER_NAME = "Other"
MAX_REASONS = 3

# Tool -> section id, built from the two tables above.
TOOL_SECTION: dict[str, str] = {
    **{tool: section for section, (_, tools) in SECTIONS.items() for tool in tools},
    **PLANNED_TOOLS,
}


class SectionScore(BaseModel):
    """One Σ section score (Layer 1)."""

    id: str
    name: str
    score: int = Field(ge=0, le=100)
    points: float = Field(ge=0)
    # Share of the section's built tools that ran (0-1); None when the
    # caller did not say which tools ran, or the section has no tool yet.
    coverage: float | None = Field(default=None, ge=0, le=1)
    tools_ran: list[str] = Field(default_factory=list)
    tools_total: int = 0
    # Findings that count as evidence (not INFO, not privacy notes).
    evidence_count: int = 0
    # Strongest evidence titles, each once, at most MAX_REASONS.
    reasons: list[str] = Field(default_factory=list)


def section_of(tool: str) -> str | None:
    """The section id a tool's findings go into (None = no section)."""
    if tool in NO_SECTION:
        return None
    return TOOL_SECTION.get(tool, OTHER)


def _tool_points(points: list[float]) -> float:
    """One tool's points: strongest first, each next one counts half."""
    return sum(value * DECAY**rank for rank, value in enumerate(sorted(points, reverse=True)))


def curve(points: float) -> int:
    """Points -> 0-100, the same soft curve as scoring.py (CURVE from points.py)."""
    return round(100 * (1 - math.exp(-points / CURVE)))


def score_sections(findings: list[Finding], ran: Iterable[str] | None = None) -> list[SectionScore]:
    """Layer 1: a Σ score for every section, in a fixed order.

    `ran`: names of the tools that ran (for coverage). Leave it out when
    unknown; coverage is then None.
    """
    ran_set = set(ran) if ran is not None else None

    # section -> tool -> points of its evidence findings
    points: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    evidence: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        section = section_of(finding.tool)
        if section is None or not is_evidence(finding):
            continue
        points[section][finding.tool].append(POINTS[finding.severity])
        evidence[section].append(finding)

    order = list(SECTIONS) + ([OTHER] if evidence.get(OTHER) else [])
    results: list[SectionScore] = []
    for section in order:
        name, tools = SECTIONS.get(section, (OTHER_NAME, ()))
        total = sum(_tool_points(p) for p in points[section].values())

        strongest = sorted(evidence[section], key=lambda f: POINTS[f.severity], reverse=True)
        reasons = list(dict.fromkeys(f.title for f in strongest))[:MAX_REASONS]

        tools_ran: list[str] = []
        coverage: float | None = None
        if ran_set is not None and tools:
            tools_ran = [t for t in tools if t in ran_set]
            coverage = round(len(tools_ran) / len(tools), 3)

        results.append(SectionScore(
            id=section,
            name=name,
            score=curve(total),
            points=round(total, 3),
            coverage=coverage,
            tools_ran=tools_ran,
            tools_total=len(tools),
            evidence_count=len(evidence[section]),
            reasons=reasons,
        ))
    return results
