"""Runs the rules. The level is the highest one that fired.

LOW isn't the default for "found nothing": it has to be earned (ADR-0016). It means that no
existing code that runs was changed, and that nothing in the change went unread. If no rule
fires and existing code did change, the analysis has a hole, and the answer is MEDIUM with that
as the reason."""

from __future__ import annotations

from dataclasses import dataclass, field

from evident.risk.reasons import RANK, Reason
from evident.risk.rules import IMPACT_RULES, RULES, RiskInput, unfinished

CHECKED = (
    "no existing code that runs was changed (only new code nothing uses yet, formatting, comments, "
    "documentation, type declarations or tests); nothing that was removed is still used; every "
    "changed file was read"
)


@dataclass
class Assessment:
    level: str
    reasons: list[Reason] = field(default_factory=list)
    checked: str = ""

    @property
    def basis(self) -> str:
        """What the level rests on: `impact` Evident found, or only `unknown`s it can't rule
        out. `none` when LOW."""
        raising = [r for r in self.reasons if r.level != "INFO"]
        if not raising:
            return "none"
        return "impact" if any(r.rule in IMPACT_RULES for r in raising) else "unknown"


def assess(x: RiskInput) -> Assessment:
    reasons = [r for rule in RULES for r in rule(x)]
    if all(r.level == "INFO" for r in reasons):
        reasons += unfinished(x)
    raising = [r for r in reasons if r.level != "INFO"]
    if not raising:
        return Assessment("LOW", reasons, CHECKED)
    level = max((r.level for r in raising), key=RANK.__getitem__)
    reasons.sort(key=lambda r: -RANK[r.level])
    return Assessment(level, reasons)
