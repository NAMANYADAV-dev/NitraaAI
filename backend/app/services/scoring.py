"""
scoring.py  -  the scoring engine: one risk score and one verdict.

WHAT IT DOES:
    `score_findings(findings)` reads every Finding from every tool and
    returns a ScoreResult:
        risk_score  0-100   how worried to be
        verdict             authentic / suspicious / manipulated / malicious
        reasons             the 1-3 findings that decided it, in plain words
        summary             one sentence for the results header

HOW THE SCORE IS MADE (two steps):

    1. POINTS. Each finding gives points by severity:
            info 0   low 6   medium 20   high 45   critical 80
       Inside ONE tool, findings are sorted strongest first and each next
       one counts half as much as the one before (1, 1/2, 1/4 ...). So five
       ELA hotspots are not five times the evidence: they are one tool
       saying the same kind of thing again. Different tools agreeing DO
       add up fully, because independent evidence is what matters.

       Some findings are not evidence of tampering at all and give 0 points,
       e.g. "Photo contains its GPS location" (a privacy warning).

    2. CURVE. points -> score with a soft curve that never passes 100:
            score = 100 x (1 - e^(-points / 50))
            6 pts -> 11    20 -> 33    45 -> 59    80 -> 80    120 -> 91

THE VERDICT (rules first, then the score must agree with it):

    malicious    any CRITICAL finding, or a HIGH one from a hidden-data tool
                 (code or commands hidden in the file)
    manipulated  any HIGH finding about editing, or MEDIUM editing evidence
                 from at least TWO different tools that agree
    suspicious   any MEDIUM finding, or many small ones (score 25+)
    authentic    nothing above: no sign of editing or hidden data found

    A single LOW finding, such as one ELA hotspot, can therefore never make
    an image "manipulated" (edges and text often trigger ELA by themselves).

    The score is then kept inside its verdict's band, so the number and the
    label never disagree:
            authentic 0-24   suspicious 25-59   manipulated 60-89   malicious 80-100

WHERE THE SCORE COMES FROM NOW (score engine, Layer 3):
    Steps 1 and 2 are done by the score engine: sections.py splits the
    points into the seven Σ sections (Layer 1), and combiner.py mixes them
    with a weight per section (Layer 2). Every weight is 1.0, so the
    combined score is exactly the score the two steps above give. This
    file keeps what it always did: the verdict rules, the bands and the
    reasons. Reliability and confidence from the combiner do NOT change
    the verdict or the score; they tell people how far to trust them.

    `score_findings(findings, combined)` takes the combiner's result when
    the caller already made one (analyze.py does, to show the sections);
    without it, it makes one itself.

WHY "AUTHENTIC" IS WORDED CAREFULLY:
    It means "the checks that ran found nothing", not "proven real". The
    summary says so, because a clean result from a few tools is not proof.
"""

from collections import defaultdict

from pydantic import BaseModel, Field

from app.schemas.analysis import Verdict
from app.schemas.finding import Finding, Severity
from app.services.combiner import CombinedScore, combine

# The shared point maths (steps 1 and 2) lives in points.py so the score
# engine files can use it without a circular import. Re-exported here, so
# `scoring.POINTS`, `scoring.is_evidence` ... keep working.
from app.services.points import CURVE, DECAY, NOT_EVIDENCE, POINTS, is_evidence  # noqa: F401

MAX_REASONS = 3

# Tools whose findings are about EDITING the picture or its metadata.
# "gps": its clock check catches a location or date taken from another
# occasion (MEDIUM when over a day apart). "c2pa": Content Credentials that
# no longer match the picture.
EDITING_TOOLS = {
    "metadata", "ela", "jpeg-quality", "thumbnail", "noise", "copy-move", "jpeg-ghost", "histogram", "gps",
    "c2pa",
}
# Tools whose findings are about HIDING data or code in the file.
HIDING_TOOLS = {"strings", "hidden-pixels", "stego", "stego-pixel", "stego-statistical", "stego-structure", "stego-frequency", "stego-payload", "stego-metadata"}


# Score band per verdict (step 3): the score is kept inside it.
BANDS: dict[Verdict, tuple[int, int]] = {
    Verdict.AUTHENTIC: (0, 24),
    Verdict.SUSPICIOUS: (25, 59),
    Verdict.MANIPULATED: (60, 89),
    Verdict.MALICIOUS: (80, 100),
}

SUMMARIES: dict[Verdict, str] = {
    Verdict.AUTHENTIC: (
        "The checks that ran found no sign of editing or hidden data. "
        "That is not proof the image is real, only that nothing stood out."
    ),
    Verdict.SUSPICIOUS: "Some things do not fit a photo straight from a camera. Worth a closer look.",
    Verdict.MANIPULATED: "Strong signs that the image or its metadata was edited.",
    Verdict.MALICIOUS: "The file hides code or dangerous data. Do not open it with anything but an image viewer.",
}


class ScoreResult(BaseModel):
    """The overall result of all tools together."""

    risk_score: int = Field(ge=0, le=100)
    verdict: Verdict
    summary: str
    # The findings that decided the verdict, strongest first, e.g.
    # ["Maker notes are from Nikon, but the camera says Canon", ...]
    reasons: list[str] = Field(default_factory=list)


def _points(findings: list[Finding]) -> float:
    """Step 1: points per tool with decay, then summed over tools."""
    by_tool: dict[str, list[float]] = defaultdict(list)
    for finding in findings:
        by_tool[finding.tool].append(POINTS[finding.severity])
    total = 0.0
    for points in by_tool.values():
        for rank, value in enumerate(sorted(points, reverse=True)):
            total += value * DECAY**rank
    return total


def _verdict(findings: list[Finding], raw_score: int) -> tuple[Verdict, list[Finding]]:
    """The verdict rules, and the findings that triggered it."""
    critical = [f for f in findings if f.severity == Severity.CRITICAL]
    high = [f for f in findings if f.severity == Severity.HIGH]
    medium = [f for f in findings if f.severity == Severity.MEDIUM]

    hiding_high = [f for f in high if f.tool in HIDING_TOOLS]
    if critical or hiding_high:
        return Verdict.MALICIOUS, critical + hiding_high

    editing_high = [f for f in high if f.tool not in HIDING_TOOLS]
    if editing_high:
        return Verdict.MANIPULATED, editing_high

    editing_medium = [f for f in medium if f.tool in EDITING_TOOLS]
    if len({f.tool for f in editing_medium}) >= 2:
        return Verdict.MANIPULATED, editing_medium

    if medium:
        return Verdict.SUSPICIOUS, medium
    if raw_score >= BANDS[Verdict.SUSPICIOUS][0]:
        return Verdict.SUSPICIOUS, [f for f in findings if f.severity == Severity.LOW]
    return Verdict.AUTHENTIC, []


def score_findings(findings: list[Finding], combined: CombinedScore | None = None) -> ScoreResult:
    """Turn every tool's findings into one risk score and one verdict.

    `combined`: the score engine's result (combiner.combine) for these same
    findings. Left out, it is made here.
    """
    if combined is None:
        combined = combine(findings)

    evidence = [f for f in findings if is_evidence(f)]

    # Steps 1 + 2 (points and curve) now come from the score engine.
    raw_score = combined.score
    verdict, deciding = _verdict(evidence, raw_score)

    low, high = BANDS[verdict]
    score = min(max(raw_score, low), high)

    # Reasons: the deciding findings first, strongest first; each title once.
    order = sorted(deciding, key=lambda f: POINTS[f.severity], reverse=True)
    reasons = list(dict.fromkeys(f.title for f in order))[:MAX_REASONS]

    return ScoreResult(risk_score=score, verdict=verdict, summary=SUMMARIES[verdict], reasons=reasons)
