"""Notes on changed lines, posted as one PR review next to the sticky comment."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Inline:
    path: str  # file in the repository
    line: int  # a head-side line GitHub shows in the diff
    body: str  # markdown
