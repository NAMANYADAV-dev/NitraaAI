"""
finding.py  -  the ONE shared shape every analysis tool returns.

WHAT IT DOES:
    Defines `Finding` (a single result/observation) and `Severity` (how
    serious it is). Every tool (ELA, metadata, stego check, location,
    device lookup ...) returns a list of Finding objects.

WHY THIS IS THE HEART OF THE PROJECT:
    Because all tools speak the same "language", the risk score, the
    dashboard and the PDF report can read ANY tool's result without
    special code for each one. Adding a new tool later = just return Findings.

EXAMPLE:
    Finding(
        tool="trailing-data",
        severity=Severity.HIGH,
        title="Hidden data after image end",
        detail="4,812 bytes found after the JPEG end marker (looks like a ZIP file).",
        evidence={"offset": 120394, "magic": "PK"},
    )
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Severity(str, Enum):
    """How serious a finding is. Ordered from harmless to worst.

    Inheriting from `str` means the value is sent to the frontend as plain
    text like "high", which is easy to use in TypeScript.
    """

    INFO = "info"          # just information (e.g. camera model)
    LOW = "low"            # small oddity, probably harmless
    MEDIUM = "medium"      # suspicious, worth a look
    HIGH = "high"          # strong sign of editing or hidden data
    CRITICAL = "critical"  # dangerous (e.g. hidden script/executable)


# Numeric weight per level. The risk-score engine (a later file) uses this
# to add findings up: higher number = counts more toward the overall risk.
SEVERITY_WEIGHT: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 3,
    Severity.HIGH: 7,
    Severity.CRITICAL: 15,
}


class Finding(BaseModel):
    """One observation produced by one analysis tool."""

    # Which tool made this finding, e.g. "ela", "metadata", "trailing-data".
    # The frontend uses it to put the finding in the right tab/panel.
    tool: str = Field(..., description="Name of the tool that produced this finding")

    # How serious it is (see Severity above).
    severity: Severity

    # Short headline, shown in lists and cards. Keep it under ~80 characters.
    title: str = Field(..., max_length=120)

    # Longer plain-language explanation for the user.
    detail: str

    # Optional extra proof: numbers, offsets, source links, or an image URL.
    # Any JSON-like data is allowed because every tool has different evidence.
    # `None` means "no extra evidence".
    evidence: dict[str, Any] | None = None
