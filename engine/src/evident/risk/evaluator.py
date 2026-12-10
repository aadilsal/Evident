"""Runs the rules. The level is the highest one that fired; with none, LOW, and the output
says what was checked, so LOW is a finding too, not an absence of one."""

from __future__ import annotations

from dataclasses import dataclass, field

from evident.risk.reasons import RANK, Reason
from evident.risk.rules import RULES, RiskInput

CHECKED = (
    "no removed symbol is still used; no route is affected; nothing in it runs when the app "
    "starts; every changed symbol has a known dependent, followed to the end; nothing unknown in "
    "the changed code's relationships; analysis coverage of the change is complete; no model, "
    "migration or sensitive service is involved"
)


@dataclass
class Assessment:
    level: str
    reasons: list[Reason] = field(default_factory=list)
    checked: str = ""


def assess(x: RiskInput) -> Assessment:
    reasons = [r for rule in RULES for r in rule(x)]
    raising = [r for r in reasons if r.level != "INFO"]
    if not raising:
        return Assessment("LOW", reasons, CHECKED)
    level = max((r.level for r in raising), key=RANK.__getitem__)
    reasons.sort(key=lambda r: -RANK[r.level])
    return Assessment(level, reasons)
