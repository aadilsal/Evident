"""Change-impact benchmark over historical PRs (docs/benchmark-methodology.md).

    python -m evident.prbench select   # apply the locked selection rule -> benchmark/prs.yaml
    python -m evident.prbench select --more 20   # go on with the same rule, appending
    python -m evident.prbench run      # evident diff on each labelled PR, scored against labels

Repos are cloned with full history but no blobs (fetched on demand), read-only: hooks off, no
submodules, no LFS, never installed or run (repo._git hardens every call).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from evident import ENGINE_VERSION
from evident.bench import repo_root, score_pr
from evident.extract import PARSED_SUFFIXES
from evident.gitdiff import _out_of_scope
from evident.models import JSON
from evident.repo import _git

HISTORY = Path("benchmark") / ".repos" / "history"
MAX_FILES = 30
MAX_LINES = 800
TARGET = 30
_MERGE = re.compile(r"^Merge pull request #(\d+)")
_SQUASH = re.compile(r"\(#(\d+)\)\s*$")
_BOT = re.compile(r"(?i)dependabot|renovate|\bbump\b|\bdeps\b|chore\(deps")
CLONE_TIMEOUT = 900


def history_clone(root: Path, owner: str, name: str) -> Path:
    dest = root / HISTORY / f"{owner}__{name}"
    if not (dest / ".git").is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/{owner}/{name}.git"  # validated parts from repos.yaml
        _git(
            ["clone", "--filter=blob:none", "--no-checkout", url, str(dest)],
            timeout=CLONE_TIMEOUT,
        )
        (dest / ".git" / "info" / "exclude").write_text(".evident/\n", encoding="utf-8")
    return dest


def checkout(dest: Path, sha: str) -> None:
    _git(["checkout", "--detach", "--force", "--quiet", sha], cwd=dest, timeout=CLONE_TIMEOUT)


def _in_scope_source(path: str) -> bool:
    return path.endswith(PARSED_SUFFIXES) and not path.endswith(".d.ts") and not _out_of_scope(path)


def candidates(dest: Path, owner: str, name: str, pinned: str) -> list[JSON]:
    """Merged PRs on the first-parent history of the pinned commit, newest first, that pass the
    locked filters. Every rejection is kept with its reason, for the record."""
    log = _git(
        ["log", "--first-parent", "--format=%H%x1f%P%x1f%an%x1f%s", pinned], cwd=dest, timeout=300
    )
    out: list[JSON] = []
    for line in log.splitlines():
        sha, parents, author, subject = line.split("\x1f", 3)
        ps = parents.split()
        merge, squash = _MERGE.match(subject), _SQUASH.search(subject)
        if len(ps) == 2 and merge:
            number, head = int(merge[1]), ps[1]
            base = _git(["merge-base", ps[0], ps[1]], cwd=dest).strip()
        elif len(ps) == 1 and squash:
            number, head, base = int(squash[1]), sha, ps[0]
        else:
            continue
        entry: JSON = {
            "repo": f"{owner}/{name}",
            "number": number,
            "base": base,
            "head": head,
            "subject": subject[:200],
        }
        entry["rejected"] = _reject(dest, base, head, author, subject)
        out.append(entry)
    return out


def _reject(dest: Path, base: str, head: str, author: str, subject: str) -> str | None:
    if _BOT.search(subject) or _BOT.search(author):
        return "dependency bot or bump"
    numstat = _git(["diff", "--no-ext-diff", "--no-textconv", "--numstat", base, head], cwd=dest)
    rows = [r.split("\t") for r in numstat.splitlines() if r.count("\t") >= 2]
    files = [r[2] for r in rows]
    lines = sum(int(r[0]) + int(r[1]) for r in rows if r[0].isdigit() and r[1].isdigit())
    if not any(_in_scope_source(f) for f in files):
        return "no in-scope source file"
    if len(files) > MAX_FILES or lines > MAX_LINES:
        return f"too large ({len(files)} files, {lines} lines)"
    ws = _git(["diff", "--no-ext-diff", "--no-textconv", "-w", "--numstat", base, head], cwd=dest)
    if not any(r.split("\t")[0] not in ("0", "-") for r in ws.splitlines() if "\t" in r):
        return "whitespace only"
    return None


def _pool(root: Path) -> list[JSON]:
    data = yaml.safe_load((root / "benchmark" / "repos.yaml").read_text(encoding="utf-8")) or {}
    return [
        r
        for section in data.values()
        if isinstance(section, list)
        for r in section
        if r.get("status") == "labelled"
    ]


def select(root: Path) -> list[JSON]:
    """Apply the locked rule: round-robin over the pool in repos.yaml order, newest first."""
    queues: list[list[JSON]] = []
    log: list[JSON] = []
    for r in _pool(root):
        dest = history_clone(root, r["owner"], r["name"])
        found = candidates(dest, r["owner"], r["name"], r["sha"])
        log += found
        queues.append([c for c in found if c["rejected"] is None])
        print(
            f"{r['owner']}/{r['name']}: {len(queues[-1])} of {len(found)} PRs kept", file=sys.stderr
        )
    picked: list[JSON] = []
    while len(picked) < TARGET and any(queues):
        for q in queues:
            if q and len(picked) < TARGET:
                picked.append(q.pop(0))
    for i, p in enumerate(picked, 1):
        p["id"] = f"pr-{i:03d}"
    record = root / "benchmark" / "prs" / "selection.json"
    record.write_text(
        json.dumps({"date": datetime.now(UTC).date().isoformat(), "candidates": log}, indent=1)
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return picked


def select_more(root: Path, count: int) -> list[JSON]:
    """The next PRs by the same locked rule, from the recorded candidates: the round-robin goes
    on where it stopped. Appends to prs.yaml; nothing already there changes."""
    record = json.loads((root / "benchmark" / "prs" / "selection.json").read_text("utf-8"))
    path = root / "benchmark" / "prs.yaml"
    text = path.read_text(encoding="utf-8")
    have = yaml.safe_load(text)["prs"]
    picked = continue_round_robin(
        [f"{r['owner']}/{r['name']}" for r in _pool(root)], record["candidates"], have, count
    )
    rows = [
        {k: p[k] for k in ("id", "repo", "number", "base", "head")}
        | {"picked": "round-robin rule, docs/benchmark-methodology.md §2", "subject": p["subject"]}
        for p in picked
    ]
    if rows:
        block = yaml.safe_dump(rows, sort_keys=False, allow_unicode=True, width=1000)
        text = text.rstrip("\n") + "\n" + "".join(f"  {x}\n" for x in block.splitlines())
        path.write_text(text, encoding="utf-8", newline="\n")
    return picked


def continue_round_robin(
    order: list[str], candidates: list[JSON], have: list[JSON], count: int
) -> list[JSON]:
    used = {(p["repo"], p["number"]) for p in have}
    queues = {
        repo: [
            c
            for c in candidates
            if c["repo"] == repo and c["rejected"] is None and (repo, c["number"]) not in used
        ]
        for repo in order
    }
    at = order.index(have[-1]["repo"]) + 1 if have else 0
    picked: list[JSON] = []
    while len(picked) < count and any(queues.values()):
        queue = queues[order[at % len(order)]]
        at += 1
        if queue:
            picked.append({**queue.pop(0), "id": f"pr-{len(have) + len(picked) + 1:03d}"})
    return picked


def run(root: Path, ids: list[str] | None) -> JSON:
    """evident diff on each PR that has labels, scored with score_pr."""
    from evident.cli import main as cli_main

    prs = (yaml.safe_load((root / "benchmark" / "prs.yaml").read_text(encoding="utf-8")) or {}).get(
        "prs", []
    )
    results: list[JSON] = []
    for pr in prs:
        labels_dir = root / "benchmark" / "prs" / pr["id"]
        if (ids and pr["id"] not in ids) or not (labels_dir / "impacted.yaml").is_file():
            continue
        owner, name = pr["repo"].split("/")
        dest = history_clone(root, owner, name)
        checkout(dest, pr["head"])
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli_main(
                ["diff", pr["base"], pr["head"], "--repo", str(dest), "--json", "--no-llm",
                 "--limit", "1000", "--fail-on", "never"]
            )  # fmt: skip
        diff: JSON = json.loads(buf.getvalue())
        labels = load_labels(labels_dir)
        score = score_pr(diff, labels)
        risk = next((r for r in diff.get("query", {}).items() if r[0] == "risk"), (None, None))[1]
        results.append({"id": pr["id"], "repo": pr["repo"], "tier": pr.get("tier"),
                        "group": pr.get("group"),
                        "risk": risk, "score": score, "diff": diff})  # fmt: skip
        print(f"{pr['id']} {pr['repo']}#{pr['number']}: {score}", file=sys.stderr)
    return {
        "date": datetime.now(UTC).date().isoformat(),
        "engine": ENGINE_VERSION,
        "results": results,
    }


REGRESSION_V1 = frozenset(f"pr-{i:03d}" for i in range(1, 11))  # frozen 2026-12-09
# The first validation set: scored blind once (v0.2), then seen while fixing what it found.
REGRESSION_V2 = frozenset(f"pr-{i:03d}" for i in range(11, 31))  # frozen 2026-12-10


REGRESSION_V3 = frozenset(f"pr-{i:03d}" for i in range(31, 51))  # frozen 2026-12-10
SAMPLES = 2000  # bootstrap resamples
MIN_REPOS = 5  # fewer repositories than this say too little for an interval


def set_of(pr_id: str) -> str:
    for name, ids in (
        ("regression-v1", REGRESSION_V1),
        ("regression-v2", REGRESSION_V2),
        ("regression-v3", REGRESSION_V3),
    ):
        if pr_id in ids:
            return name
    return "blind-1" if pr_id <= "pr-071" else "blind-2"


def _sets(r: JSON) -> list[str]:
    """A cohort is reported whole and, when it has both, as applications and libraries apart."""
    name = set_of(r["id"])
    return [name, f"{name}-{r['group']}"] if r.get("group") else [name]


def _ratio(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def load_labels(folder: Path, *, corrected: bool = False) -> JSON:
    """A PR's labels as committed before the run: what two labellers settled on when there were
    two (`agreed.yaml`), otherwise the first labeller's. With `corrected`, the audited additions
    (`corrections.yaml`) on top. No file is ever edited afterwards."""
    agreed = folder / "agreed.yaml"
    source = agreed if agreed.is_file() else folder / "impacted.yaml"
    labels: JSON = yaml.safe_load(source.read_text("utf-8")) or {}
    extra = folder / "corrections.yaml"
    if corrected and extra.is_file():
        data = yaml.safe_load(extra.read_text("utf-8")) or {}
        drop = {x["id"] for x in data.get("remove") or []}
        kept = [a for a in labels.get("affected") or [] if a["id"] not in drop]
        labels = {**labels, "affected": [*kept, *(data.get("add") or [])]}
    return labels


def _tally(r: JSON, labels_root: Path, corrected: bool = False) -> dict[str, int]:
    """One PR's counts. Everything a summary says is a sum of these."""
    labels = load_labels(labels_root / r["id"], corrected=corrected)
    truth = {a["id"]: a for a in labels.get("affected") or []}
    rows = r["diff"].get("results", [])
    reported = {
        x["id"]: x
        for x in rows
        if x.get("type") in ("route", "affected")
        and x.get("id")
        and (x.get("attrs") or {}).get("kind") != "binding"  # labels don't list bindings
        and not x["id"].startswith("module:")
    }
    edited = {x["id"]: x for x in rows if x.get("type") == "changed" and x.get("id")}
    gone = {x["id"]: x for x in rows if x.get("type") == "removed" and x.get("id")}
    firm = {i for i, x in reported.items() if (x.get("attrs") or {}).get("confidence") != "low"} | (
        (set(edited) | set(gone)) & set(truth)
    )
    possible = set(reported) - firm
    for i, x in (gone | edited).items():
        reported.setdefault(i, x)
    hit = set(reported) & set(truth)
    paths = [i for i in hit if truth[i].get("path")]
    unknown = {x["id"] for x in rows if x.get("type") == "unknown"}
    level = r.get("risk") or "LOW"
    has_route = any(i.startswith("route:") for i in truth)
    startup = bool(labels.get("startup"))
    # A change to whether the app starts matters even when no route's logic changes.
    matters = has_route or startup
    return {
        "prs": 1,
        "found": len(hit),
        "truth": len(truth),
        "confirmed": len(firm & set(truth)),
        "claims": len(firm),
        "possible": len(possible),
        "possibleRight": len(possible & set(truth)),
        "exact": sum(1 for i in paths if reported[i].get("evidence") == truth[i]["path"]),
        "withPath": len(paths),
        "changed": len(edited),
        "unknown": len(set(edited) & unknown),
        "LOW": level == "LOW",
        "MEDIUM": level == "MEDIUM",
        "HIGH": level == "HIGH",
        "routeImpact": has_route,
        "startup": startup,
        "silent": level == "LOW" and matters,
    }


def _add(tallies: list[dict[str, int]]) -> dict[str, int]:
    return {k: sum(int(t[k]) for t in tallies) for k in tallies[0]}


def _rates(t: dict[str, int]) -> JSON:
    return {
        "prs": t["prs"],
        "recall": _ratio(t["found"], t["truth"]),
        "firmRecall": _ratio(t["confirmed"], t["truth"]),
        "precision": _ratio(t["confirmed"], t["claims"]),
        "possiblePrecision": _ratio(t["possibleRight"], t["possible"]),
        "unknownRate": _ratio(t["unknown"], t["changed"]),
        "silentLow": t["silent"],
        "silentLowRate": _ratio(t["silent"], t["prs"]),
    }


def _interval(groups: list[dict[str, int]], num: str, den: str) -> list[float] | None:
    """95% interval, resampling repositories: PRs from one codebase fail together."""
    if len(groups) < MIN_REPOS:
        return None
    rng = random.Random(0)  # noqa: S311 (a reproducible resample, not security)
    got = []
    for _ in range(SAMPLES):
        pick = _add([rng.choice(groups) for _ in groups])
        if pick[den]:
            got.append(pick[num] / pick[den])
    got.sort()
    return [round(got[int(len(got) * q)], 4) for q in (0.025, 0.975)] if got else None


def _wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    """95% interval for a small count: 0 of 20 doesn't mean never."""
    p, d = k / n, 1 + z * z / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0.0, (mid - half) / d), 4), round(min(1.0, (mid + half) / d), 4)]


def summarize(results: list[JSON], labels_root: Path, *, corrected: bool = False) -> JSON:
    """Per set: totals over PRs, averages over repositories, each repository, and intervals
    (docs/benchmark-methodology.md §6)."""
    sets: dict[str, dict[str, list[dict[str, int]]]] = {}
    for r in results:
        tally = _tally(r, labels_root, corrected)
        for name in _sets(r):
            sets.setdefault(name, {}).setdefault(r.get("repo", "?"), []).append(tally)
    out: JSON = {}
    for name, by_repo in sorted(sets.items()):
        groups = {repo: _add(ts) for repo, ts in by_repo.items()}
        t = _add(list(groups.values()))
        repos = {repo: _rates(g) for repo, g in groups.items()}

        def macro(key: str, repos: dict[str, JSON] = repos) -> float | None:
            vals = [r[key] for r in repos.values() if r[key] is not None]
            return round(sum(vals) / len(vals), 4) if vals else None

        out[name] = _rates(t) | {
            "pathQuality": _ratio(t["exact"], t["withPath"]),
            "riskDistribution": {k: t[k] for k in ("LOW", "MEDIUM", "HIGH")},
            "prsWithRouteImpact": t["routeImpact"],
            "prsWithStartupImpact": t["startup"],
            "lowPrecision": _ratio(t["LOW"] - t["silent"], t["LOW"]),
            "counts": {
                k: t[k]
                for k in ("found", "truth", "confirmed", "claims", "possible", "possibleRight")
            },
            "macro": {k: macro(k) for k in ("recall", "firmRecall", "precision", "unknownRate")},
            "interval95": {
                "recall": _interval(list(groups.values()), "found", "truth"),
                "firmRecall": _interval(list(groups.values()), "confirmed", "truth"),
                "precision": _interval(list(groups.values()), "confirmed", "claims"),
                "silentLowRate": _wilson(t["silent"], t["prs"]),
            },
            "reposWithoutSilentLow": sum(1 for g in groups.values() if not g["silent"]),
            "repos": repos,
        }
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="evident.prbench", description=__doc__)
    ap.add_argument("command", choices=["select", "run"])
    ap.add_argument("--more", type=int, help="select: append the next N PRs by the same rule")
    ap.add_argument("--id", action="append", help="only this PR id (run)")
    ap.add_argument("--write", type=Path, help="write the run's results JSON here")
    args = ap.parse_args(argv)
    root = repo_root()
    if args.command == "select":
        picked = select_more(root, args.more) if args.more else select(root)
        for p in picked:
            print(f"{p['id']}  {p['repo']}#{p['number']}  {p['subject'][:70]}")
        return 0
    out: Any = run(root, args.id)
    labels_root = root / "benchmark" / "prs"
    out["summary"] = summarize(out["results"], labels_root)
    print(json.dumps(out["summary"], indent=1))
    if any((labels_root / r["id"] / "corrections.yaml").is_file() for r in out["results"]):
        out["summaryCorrected"] = summarize(out["results"], labels_root, corrected=True)
    if args.write:
        args.write.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
