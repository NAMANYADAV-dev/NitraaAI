"""
combiner.py  -  score engine, Layer 2: mix the Σ sections into one result.

WHAT IT DOES:
    `combine(findings, ran)` asks Layer 1 (sections.py) for the seven Σ
    section scores, then works out:

        points / score   a WEIGHTED MIX of the sections' points, put
                         through the same soft curve (0-100)
        reliability 0-1  how much this FILE lets the tools see
                         (heavy JPEG compression and re-saving by a social
                         app wipe out editing traces)
        coverage    0-1  how many of the built tools ran
        agreement   0-1  do the sections point the same way?
        confidence       High / Medium / Low, from the three numbers above

    It does NOT give the verdict. scoring.py keeps its verdict rules, bands
    and reasons (Layer 3 makes scoring.py read this result).

WHY NOTHING CHANGES TODAY (on purpose):
    Every section weight is 1.0, and Layer 1's sections add up exactly to
    today's scoring.py points, so the combined points ARE today's points.
    Weights get tuned on labelled test images (PLAN.md, Phase 8). No guessed
    weights. A caller can pass other weights already, for testing.

RELIABILITY (starting values, tuned in Phase 8 with the weights):
    Starts at 1.0 and is multiplied down:
        JPEG quality   >= 90 -> x1.0, falling in a straight line to x0.5
                       at quality 50 and below. No JPEG -> x1.0.
        service        "Shared through X" (strong clues)        -> x0.6
                       "Possibly shared through X" (size only)  -> x0.85
    It never goes below 0.3: even a squeezed file still tells us something.
    Each cut comes with a short note, so the report can say WHY.

AGREEMENT:
    A section "flags" when its score reaches FLAG (25, where "Suspicious"
    starts). Nothing flagged -> 1.0 (all sections agree: nothing seen).
    One section flagged alone -> 0.6 (nobody backs it up).
    Two or more flagged -> 1.0 (they back each other up).

CONFIDENCE:
    The geometric mean of coverage, reliability and agreement, so one weak
    number pulls it down and cannot be hidden by two strong ones. When
    coverage is unknown (the caller did not pass `ran`), it is left out.
        >= 0.85 High,   >= 0.5 Medium,   below Low.
    0.85 (not 0.75): with every tool run and the sections agreeing, High
    needs reliability of at least 0.85^3 = 0.61. So JPEG quality 59 or
    lower, or a "Shared through ..." copy (0.6), shows Medium, not High.

SAME-REGION BOOST (Phase 7, from the forensic heatmap):
    Two edit tools pointing at the SAME spot of the picture is stronger
    evidence than two tools pointing at different spots: their false
    alarms happen in different places, a pasted object fools them in the
    same place. The heatmap (heatmap.py) marks those spots as regions with
    the list of tools pointing there.

    A region counts only when at least MIN_BOOST_TOOLS (2) of its tools
    ALSO made an evidence finding (not INFO). So the boost only makes
    existing evidence count more: a heatmap spot with no finding behind it
    never adds points by itself.

        boost of one region = BOOST_PER_TOOL x (tools with findings - 1)
                              x the region's peak (0-1)
    The strongest region counts fully, the next half, the next a quarter
    (like several findings of one tool), and the total is capped at
    MAX_BOOST (20 points = one MEDIUM finding).

    What it can and cannot change: it raises the score, so it can move an
    image from "authentic" into "suspicious" (score 25+) and move a score
    higher inside its band. It can NEVER make "manipulated" or
    "malicious": those come from scoring.py's rules (a HIGH edit finding,
    MEDIUM evidence from two tools, hidden code), not from the score.

    BOOST_PER_TOOL and MAX_BOOST are starting values, tuned on labelled
    images together with the section weights (PLAN.md, score step 5).
    No regions passed (old callers, tests) -> 0 points, exactly as before.
"""

import math
from collections.abc import Iterable
from enum import Enum

from pydantic import BaseModel, Field

from app.schemas.finding import Finding
from app.services.forensics.heatmap import HeatmapRegion
from app.services.points import DECAY, is_evidence
from app.services.sections import SectionScore, curve, score_sections

# ------------------------------------------------------------- weights --
DEFAULT_WEIGHT = 1.0  # every section, until tuned on labelled images

# --------------------------------------------------------- reliability --
QUALITY_FULL = 90        # JPEG quality at or above this: no cut
QUALITY_FLOOR = 50       # at or below this: the biggest cut
QUALITY_MIN_FACTOR = 0.5
SHARED_FACTOR = 0.6      # "Shared through ..." (strong clues)
MAYBE_SHARED_FACTOR = 0.85  # "Possibly shared through ..." (size only)
MIN_RELIABILITY = 0.3

# ----------------------------------------------------------- agreement --
FLAG = 25                # a section "flags" from this score (Suspicious band)
LONE_FLAG_AGREEMENT = 0.6

# ------------------------------------------------- same-region boost --
MIN_BOOST_TOOLS = 2      # tools with findings that must point at one region
BOOST_PER_TOOL = 10.0    # points per agreeing tool beyond the first, at peak 1.0
MAX_BOOST = 20.0         # never more than one MEDIUM finding's worth

# Plain names for the boost note.
TOOL_NAMES = {"ela": "ELA", "noise": "noise", "copy-move": "copy-move", "jpeg-ghost": "JPEG ghost"}

# ---------------------------------------------------------- confidence --
HIGH = 0.85
MEDIUM = 0.5


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CombinedScore(BaseModel):
    """Layer 2: the sections mixed into one result (no verdict yet)."""

    sections: list[SectionScore]
    weights: dict[str, float]
    points: float = Field(ge=0)
    score: int = Field(ge=0, le=100)
    reliability: float = Field(ge=0, le=1)
    # Why reliability went down, in plain words (empty when it is 1.0).
    reliability_notes: list[str] = Field(default_factory=list)
    # None when the caller did not say which tools ran.
    coverage: float | None = Field(default=None, ge=0, le=1)
    agreement: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    confidence_level: Confidence
    # Same-region boost: points added because tools agree on one spot (0 = none).
    region_boost: float = Field(default=0.0, ge=0)
    # Why, in plain words, e.g. "ELA and JPEG ghost point at the same area".
    region_boost_note: str | None = None


# ------------------------------------------------------------- pieces --
def _jpeg_quality(findings: list[Finding]) -> int | None:
    """The JPEG quality the jpeg-quality tool found, or None (not a JPEG)."""
    for finding in findings:
        if finding.tool != "jpeg-quality" or not finding.evidence:
            continue
        quality = finding.evidence.get("quality", finding.evidence.get("nearest_quality"))
        if isinstance(quality, (int, float)):
            return int(quality)
    return None


def _quality_factor(quality: int) -> float:
    """Straight line from 1.0 at QUALITY_FULL down to the minimum at QUALITY_FLOOR."""
    if quality >= QUALITY_FULL:
        return 1.0
    if quality <= QUALITY_FLOOR:
        return QUALITY_MIN_FACTOR
    share = (quality - QUALITY_FLOOR) / (QUALITY_FULL - QUALITY_FLOOR)
    return QUALITY_MIN_FACTOR + share * (1.0 - QUALITY_MIN_FACTOR)


def reliability(findings: list[Finding]) -> tuple[float, list[str]]:
    """How much this file lets the tools see (0-1), and why it went down."""
    value = 1.0
    notes: list[str] = []

    quality = _jpeg_quality(findings)
    if quality is not None and quality < QUALITY_FULL:
        value *= _quality_factor(quality)
        notes.append(f"Saved at JPEG quality {quality}: compression hides fine editing traces.")

    # The service tool gives one finding: "Shared through X" (it lists the
    # strong clues it saw) or "Possibly shared through X" (only the size fits).
    for finding in findings:
        if finding.tool != "service":
            continue
        if finding.evidence and "clues" in finding.evidence:
            value *= SHARED_FACTOR
            notes.append(f"{finding.title}: the app saved the photo again and removed metadata.")
        else:
            value *= MAYBE_SHARED_FACTOR
            notes.append(f"{finding.title}: if so, its metadata and some traces are gone.")
        break

    return round(max(value, MIN_RELIABILITY), 3), notes


def coverage(sections: list[SectionScore]) -> float | None:
    """Built tools that ran / built tools, over all sections (None = unknown)."""
    known = [s for s in sections if s.coverage is not None and s.tools_total]
    if not known:
        return None
    total = sum(s.tools_total for s in known)
    return round(sum(len(s.tools_ran) for s in known) / total, 3)


def agreement(sections: list[SectionScore]) -> float:
    """Do the sections point the same way? (see AGREEMENT above)"""
    flagged = sum(1 for s in sections if s.score >= FLAG)
    return LONE_FLAG_AGREEMENT if flagged == 1 else 1.0


def region_boost(findings: list[Finding], regions: list[HeatmapRegion] | None = None) -> tuple[float, str | None]:
    """Extra points when edit tools with evidence agree on the same spot
    (see SAME-REGION BOOST above). Returns (points, plain-words note)."""
    if not regions:
        return 0.0, None
    with_evidence = {f.tool for f in findings if is_evidence(f)}
    boosts: list[tuple[float, list[str]]] = []
    for region in regions:
        backed = [t for t in region.tools if t in with_evidence]
        if len(backed) >= MIN_BOOST_TOOLS:
            boosts.append((BOOST_PER_TOOL * (len(backed) - 1) * region.peak, backed))
    if not boosts:
        return 0.0, None
    boosts.sort(key=lambda b: b[0], reverse=True)
    points = min(MAX_BOOST, sum(value * DECAY**rank for rank, (value, _) in enumerate(boosts)))
    names = [TOOL_NAMES.get(t, t) for t in boosts[0][1]]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    more = f" (and {len(boosts) - 1} more area{'s' if len(boosts) > 2 else ''})" if len(boosts) > 1 else ""
    return round(points, 3), f"{joined} point at the same area of the picture{more}"


def confidence(*factors: float | None) -> tuple[float, Confidence]:
    """Geometric mean of the known factors -> (value, level)."""
    known = [max(f, 0.0) for f in factors if f is not None]
    if not known or min(known) == 0:
        value = 0.0
    else:
        value = math.exp(sum(math.log(f) for f in known) / len(known))
    value = round(value, 3)
    level = Confidence.HIGH if value >= HIGH else Confidence.MEDIUM if value >= MEDIUM else Confidence.LOW
    return value, level


# --------------------------------------------------------------- main --
def combine(
    findings: list[Finding],
    ran: Iterable[str] | None = None,
    weights: dict[str, float] | None = None,
    regions: list[HeatmapRegion] | None = None,
) -> CombinedScore:
    """Layer 2: sections -> one weighted score, reliability and confidence.

    `ran`: names of the tools that ran (for coverage); leave out if unknown.
    `weights`: section id -> weight; any section not named gets 1.0.
    `regions`: the forensic heatmap's regions, for the same-region boost;
    leave out for no boost.
    """
    sections = score_sections(findings, ran)
    used = {s.id: (weights or {}).get(s.id, DEFAULT_WEIGHT) for s in sections}

    boost, boost_note = region_boost(findings, regions)
    points = sum(used[s.id] * s.points for s in sections) + boost
    rel, notes = reliability(findings)
    cov = coverage(sections)
    agree = agreement(sections)
    conf, level = confidence(cov, rel, agree)

    return CombinedScore(
        sections=sections,
        weights=used,
        points=round(points, 3),
        score=curve(points),
        reliability=rel,
        reliability_notes=notes,
        coverage=cov,
        agreement=agree,
        confidence=conf,
        confidence_level=level,
        region_boost=boost,
        region_boost_note=boost_note,
    )
