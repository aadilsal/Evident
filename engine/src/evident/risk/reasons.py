"""A risk reason: which rule fired, at what level, why, and the lines that prove it."""

from __future__ import annotations

from dataclasses import dataclass

LEVELS = ("INFO", "LOW", "MEDIUM", "HIGH")
RANK = {level: i for i, level in enumerate(LEVELS)}


@dataclass(frozen=True)
class Reason:
    rule: str
    level: str  # INFO never raises the assessment; it adds context
    message: str
    evidence: tuple[str, ...] = ()
