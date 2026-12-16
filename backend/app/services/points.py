"""
points.py  -  the point maths every part of the score engine shares.

WHAT IT HOLDS:
    POINTS        points per severity: info 0, low 6, medium 20, high 45,
                  critical 80
    CURVE         how fast points climb toward 100 (bigger = slower)
    DECAY         inside ONE tool, each next finding counts this much less
    is_evidence   does a finding count toward the score at all?

WHY ITS OWN FILE:
    scoring.py (the verdict), sections.py (Layer 1) and combiner.py
    (Layer 2) all need these numbers, and the result schema
    (schemas/analysis.py) holds the combiner's answer. If the numbers lived
    in scoring.py, the imports would go round in a circle:
        analysis -> combiner -> sections -> scoring -> analysis
    This file imports only the Finding schema, so the circle is gone.
    scoring.py still re-exports every name here, so older code keeps
    working. The full explanation of the maths stays in scoring.py.
"""

from app.schemas.finding import Finding, Severity

# Points per severity.
POINTS: dict[Severity, float] = {
    Severity.INFO: 0,
    Severity.LOW: 6,
    Severity.MEDIUM: 20,
    Severity.HIGH: 45,
    Severity.CRITICAL: 80,
}

CURVE = 50          # bigger = slower climb toward 100
DECAY = 0.5         # each next finding from the same tool counts this much less

# Findings that are true but say nothing about tampering (title starts with).
NOT_EVIDENCE = (
    "Photo contains its GPS location",   # privacy warning
)


def is_evidence(finding: Finding) -> bool:
    """Does this finding count toward the score? (Not INFO, not a privacy note.)"""
    return finding.severity != Severity.INFO and not finding.title.startswith(NOT_EVIDENCE)
