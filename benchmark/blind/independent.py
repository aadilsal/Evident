"""The PRs a second person labels, and how far the two labellers agree.

Rule: benchmark/labeller-guide.md. Usage (from engine/):
  uv run python ../benchmark/blind/independent.py pick       # which 15 PRs of cohort 2
  uv run python ../benchmark/blind/independent.py agree      # after both have committed labels
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COHORT = 2
COUNT = 15


def pick(doc: dict, count: int = COUNT) -> list[str]:
    """Random order fixed by the cohort's seed, so nobody chooses."""
    prs = [f"{r['owner']}/{r['name']}#{p['number']}" for r in doc["repos"] for p in r["prs"]]
    key = doc["seed"]
    prs.sort(key=lambda p: hashlib.sha256(f"{key}independent{p}".encode()).hexdigest())
    return prs[:count]


def agreement(pairs: list[tuple[set[str], set[str]]]) -> float | None:
    """2 x listed by both / (listed by one + listed by the other). Nobody lists what isn't
    affected, so a kappa, which needs agreed negatives, can't be computed."""
    total = sum(len(a) + len(b) for a, b in pairs)
    return round(2 * sum(len(a & b) for a, b in pairs) / total, 4) if total else None


def listed(path: Path) -> set[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {a["id"] for a in data.get("affected") or []}


def main() -> int:
    if sys.argv[1:] == ["pick"]:
        source = ROOT / "benchmark" / "blind" / f"cohort-{COHORT}.yaml"
        for pr in pick(yaml.safe_load(source.read_text(encoding="utf-8"))):
            print(f"https://github.com/{pr.replace('#', '/pull/')}")
        return 0
    if sys.argv[1:] != ["agree"]:
        raise SystemExit(__doc__)
    pairs = []
    for second in sorted((ROOT / "benchmark" / "prs").glob("*/independent.yaml")):
        a, b = listed(second.with_name("impacted.yaml")), listed(second)
        pairs.append((a, b))
        print(
            f"{second.parent.name}: both {len(a & b)}, only first {len(a - b)}, "
            f"only second {len(b - a)}"
        )
    print(f"agreement over {len(pairs)} PRs: {agreement(pairs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
