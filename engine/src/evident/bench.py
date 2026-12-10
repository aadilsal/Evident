"""`evident-bench`: score the engine against hand-labelled ground truth.

Match rules, optional items and metrics follow docs/labelling-guide.md exactly. Repos are cloned
read-only at their pinned SHA (never installed or run). With `--baseline`, exits 1 if any
category's micro-averaged precision or recall drops by more than 2 points.

`--held-out` scores the repos the engine wasn't developed on (ADR-0009), adding bootstrap
intervals and the strict score.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from evident import ENGINE_VERSION
from evident.analyze import analyze
from evident.models import AnalysisError, Graph
from evident.query import GraphIndex, walk
from evident.repo import local_dirty, local_head

JSON = dict[str, Any]
CATEGORIES = ("routes", "models", "services", "edges")
GATE_POINTS = 2.0
FRAMEWORK_ADAPTER = {"next-app-router": "nextjs"}


def repo_root() -> Path:
    for d in [Path.cwd(), *Path.cwd().parents, *Path(__file__).resolve().parents]:
        if (d / "benchmark" / "repos.yaml").is_file():
            return d
    raise SystemExit("benchmark/repos.yaml not found")


def norm_path(path: str) -> str:
    path = path.rstrip("/") or "/"
    return re.sub(r"(?<=/):[A-Za-z0-9_-]+\*?\??", ":_", path)


def route_key(method: str, path: str, kind: str | None = None) -> str:
    """Labelling-guide match key; layouts are separate routes from pages at the same path."""
    suffix = " (layout)" if kind == "layout" else ""
    return f"{method.upper()} {norm_path(path)}{suffix}"


# --- predictions --------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    category: str
    key: str
    adapter: str | None = None
    dynamic: bool = False  # engine marked it dynamic: scored like an optional item


def predictions(graph: Graph) -> set[Item]:
    idx = GraphIndex(graph)
    out: set[Item] = set()
    for n in graph.nodes:
        if n.type == "route":
            fw = str(n.attrs.get("framework"))
            key = route_key(str(n.attrs["method"]), str(n.attrs["path"]), n.attrs.get("kind"))
            dyn = bool(n.attrs.get("dynamic"))
            out.add(Item("routes", key, FRAMEWORK_ADAPTER.get(fw, fw), dyn))
            fns = [
                h.node_id
                for h in walk(
                    idx, [n.id], forward=True, depth=12, edge_types=frozenset({"handles", "calls"})
                )
                if idx.nodes[h.node_id].type in ("handler", "function")
            ]
            for fn in fns:
                for e in idx.outgoing[fn]:
                    if e.type in ("reads", "writes") and e.dst.startswith("model:"):
                        model = idx.nodes[e.dst]
                        op = "read" if e.type == "reads" else "write"
                        edge_key = f"{key} -> {model.label} {op}"
                        out.add(Item("edges", edge_key, model.attrs.get("orm"), dyn))
        elif n.type == "model":
            out.add(Item("models", n.label, n.attrs.get("orm")))
        elif n.type == "service":
            out.add(Item("services", str(n.attrs["provider"])))
    return out


# --- ground truth -------------------------------------------------------------


def truth_items(gt: JSON) -> tuple[set[Item], set[Item]]:
    """(required items, optional items)."""
    required: set[Item] = set()
    optional: set[Item] = set()

    def add(item: Item, entry: JSON) -> None:
        (optional if entry.get("optional") else required).add(item)

    for r in gt.get("routes") or []:
        add(Item("routes", route_key(r["method"], r["path"], r.get("kind")), r.get("framework")), r)
    for m in gt.get("models") or []:
        add(Item("models", m["name"], m.get("orm")), m)
    for s in gt.get("services") or []:
        add(Item("services", s["provider"]), s)
    for e in gt.get("edges") or []:
        method, _, path = e["route"].partition(" ")
        kind = "layout" if path.endswith(" (layout)") else None
        key = f"{route_key(method, path.removesuffix(' (layout)'), kind)} -> {e['model']} {e['op']}"
        add(Item("edges", key, e.get("orm")), e)
    return required, optional - required


# --- scoring ------------------------------------------------------------------


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    unmatched: int = 0  # predictions matching nothing, optional or not
    predicted: int = 0
    misses: list[str] = field(default_factory=list)
    extras: list[str] = field(default_factory=list)

    def add(self, other: Score) -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn
        self.unmatched += other.unmatched
        self.predicted += other.predicted

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    @property
    def hallucination(self) -> float:
        return self.unmatched / self.predicted if self.predicted else 0.0

    def to_dict(self) -> JSON:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "hallucinationRate": round(self.hallucination, 4),
        }


def score(pred: set[Item], required: set[Item], optional: set[Item]) -> dict[str, Score]:
    """Per category; matching ignores the adapter tag."""
    out: dict[str, Score] = {}
    for cat in CATEGORIES:
        p = {i.key for i in pred if i.category == cat}
        strict = {i.key for i in pred if i.category == cat and not i.dynamic}
        req = {i.key for i in required if i.category == cat}
        opt = {i.key for i in optional if i.category == cat}
        s = Score(predicted=len(p))
        s.tp = len(p & req)
        s.fp = len(strict - req - opt)
        s.fn = len(req - p)
        s.unmatched = len(p - req - opt)
        s.misses = sorted(req - p)
        s.extras = sorted(strict - req - opt)
        out[cat] = s
    return out


def score_by_adapter(pred: set[Item], required: set[Item], optional: set[Item]) -> dict[str, JSON]:
    adapters = {i.adapter for i in required | pred if i.adapter}
    out: dict[str, JSON] = {}
    for a in sorted(adapters):
        sub = score(
            {i for i in pred if i.adapter == a},
            {i for i in required if i.adapter == a},
            {i for i in optional if i.adapter == a},
        )
        out[a] = {c: s.to_dict() for c, s in sub.items() if s.tp + s.fp + s.fn}
    return out


# --- runner -------------------------------------------------------------------


def _bench_dir(root: Path, held_out: bool) -> Path:
    return root / "benchmark" / "held-out" if held_out else root / "benchmark"


def _repos(root: Path, held_out: bool = False) -> list[JSON]:
    listing = _bench_dir(root, held_out) / "repos.yaml"
    data = yaml.safe_load(listing.read_text(encoding="utf-8")) or {}
    return [r for section in data.values() if isinstance(section, list) for r in section]


def drop_unlabelled(pred: set[Item], gt: JSON) -> tuple[set[Item], set[str]]:
    """A repo may skip a category (`unlabelled: [edges]`); its predictions then don't count."""
    skipped = {c for c in gt.get("unlabelled") or [] if c in CATEGORIES}
    return {i for i in pred if i.category not in skipped}, skipped


def strict(
    pred: set[Item], required: set[Item], optional: set[Item]
) -> tuple[set[Item], set[Item]]:
    """No free passes: dynamic predictions count, and optional labels must be found."""
    return {Item(i.category, i.key, i.adapter) for i in pred}, required | optional


def run_repo(root: Path, repo: JSON, held_out: bool = False) -> JSON | None:
    truth = _bench_dir(root, held_out) / "ground-truth"
    gt_path = truth / f"{repo['owner']}__{repo['name']}.yaml"
    if not gt_path.is_file():
        return None
    gt = yaml.safe_load(gt_path.read_text(encoding="utf-8"))
    url = f"https://github.com/{repo['owner']}/{repo['name']}/tree/{repo['sha']}"
    # A labeller's read-only clone at the pinned commit saves a fetch (never in CI).
    local = root / "benchmark" / ".repos" / "src" / repo["name"]
    target = str(local) if local_head(local) == repo["sha"] and not local_dirty(local) else url
    started = time.perf_counter()
    try:
        graph = analyze(target, use_llm=False, cache_root=root / "benchmark" / ".repos").graph
    except AnalysisError:
        # Network hiccups (slow GitHub fetches) shouldn't sink the run: try once more.
        graph = analyze(target, use_llm=False, cache_root=root / "benchmark" / ".repos").graph
    seconds = time.perf_counter() - started
    required, optional = truth_items(gt)
    pred, skipped = drop_unlabelled(predictions(graph), gt)
    scores = {c: s for c, s in score(pred, required, optional).items() if c not in skipped}
    return {
        "repo": f"{repo['owner']}/{repo['name']}",
        "sha": repo["sha"],
        "seconds": round(seconds, 2),
        **({"coverage": coverage_counts(graph.coverage)} if graph.coverage else {}),
        **({"unlabelled": sorted(skipped)} if skipped else {}),
        "categories": {c: s.to_dict() for c, s in scores.items()},
        "misses": {c: s.misses for c, s in scores.items() if s.misses},
        "extras": {c: s.extras for c, s in scores.items() if s.extras},
        "byAdapter": score_by_adapter(pred, required, optional),
        "strict": {
            c: s.to_dict()
            for c, s in score(*strict(pred, required, optional), set()).items()
            if c not in skipped
        },
        "_scores": scores,
        "_items": (pred, required, optional),
    }


def coverage_counts(coverage: JSON) -> JSON:
    keys = ("discovered", "resolved", "gaps")
    return {cat: {k: c[k] for k in keys if k in c} for cat, c in coverage.items()}


def total_coverage(repos: list[JSON]) -> JSON:
    """Analysis coverage summed over repos (micro), so big repos weigh what they contain."""
    out: JSON = {}
    for r in repos:
        for cat, c in r.get("coverage", {}).items():
            t = out.setdefault(cat, {"discovered": 0, "resolved": 0})
            t["discovered"] += c["discovered"]
            t["resolved"] += c["resolved"]
    for t in out.values():
        t["ratio"] = round(t["resolved"] / t["discovered"], 4) if t["discovered"] else None
    return out


def coverage_trend(current: JSON, baseline: JSON) -> str:
    """Coverage now vs the baseline engine. Reported, never gated: discovering more (a wider
    engine) can lower a ratio while the engine got better."""
    cur, base = current.get("coverage", {}), baseline.get("coverage", {})
    lines = [
        f"| Analysis coverage | {baseline.get('engineVersion', 'baseline')} | "
        f"{current.get('engineVersion', 'now')} | Change |",
        "| --- | --: | --: | --: |",
    ]

    def fmt(c: JSON | None) -> str:
        if not c or c.get("ratio") is None:
            return "n/a"
        return f"{c['ratio']:.1%} ({c['resolved']}/{c['discovered']})"

    for cat in sorted({*cur, *base}):
        a, b = base.get(cat), cur.get(cat)
        ra, rb = (a or {}).get("ratio"), (b or {}).get("ratio")
        change = f"{(rb - ra) * 100:+.1f} pts" if ra is not None and rb is not None else "new"
        lines.append(f"| {cat} | {fmt(a)} | {fmt(b)} | {change} |")
    return "\n".join(lines)


def summarise(results: list[JSON]) -> JSON:
    total = {c: Score() for c in CATEGORIES}
    pred_all: set[Item] = set()
    req_all: set[Item] = set()
    opt_all: set[Item] = set()
    for r in results:
        for c, s in r["_scores"].items():
            total[c].add(s)
        pred, req, opt = r["_items"]
        tag = r["repo"] + "::"
        pred_all |= {Item(i.category, tag + i.key, i.adapter, i.dynamic) for i in pred}
        req_all |= {Item(i.category, tag + i.key, i.adapter) for i in req}
        opt_all |= {Item(i.category, tag + i.key, i.adapter) for i in opt}
    repos = [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]
    return {
        "engineVersion": ENGINE_VERSION,
        "categories": {c: s.to_dict() for c, s in total.items()},
        "coverage": total_coverage(repos),
        "byAdapter": score_by_adapter(pred_all, req_all, opt_all),
        "repos": repos,
    }


def _micro(rows: list[JSON]) -> tuple[float, float]:
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))
    s = Score(tp=tp, fp=fp, fn=fn)
    return s.precision, s.recall


def held_out_report(repos: list[JSON], *, samples: int = 10_000) -> JSON:
    """Micro scores with a 95% interval from resampling repos (errors cluster by repo), the
    per-repo spread, and the strict score. Deterministic: the seed is fixed."""
    out: JSON = {}
    for cat in CATEGORIES:
        rows = [r["categories"][cat] for r in repos if cat in r["categories"]]
        hard = [r["strict"][cat] for r in repos if cat in r["strict"]]
        rows = [r for r in rows if r["tp"] + r["fp"] + r["fn"]]
        if not rows:
            continue
        rng = random.Random(0)  # noqa: S311 - resampling, not security
        draws = [_micro(rng.choices(rows, k=len(rows))) for _ in range(samples)]
        lo, hi = int(samples * 0.025), int(samples * 0.975) - 1
        f1s = sorted(r["f1"] for r in rows)
        out[cat] = {
            "repos": len(rows),
            "items": sum(r["tp"] + r["fn"] for r in rows),
            **{
                name: {
                    "value": round(_micro(rows)[i], 4),
                    "low": round(sorted(d[i] for d in draws)[lo], 4),
                    "high": round(sorted(d[i] for d in draws)[hi], 4),
                    "strict": round(_micro(hard)[i], 4),
                }
                for i, name in enumerate(("precision", "recall"))
            },
            "f1Median": round(statistics.median(f1s), 4),
            "f1Worst": f1s[0],
            "perfectRepos": sum(1 for f in f1s if f == 1.0),
        }
    return out


HONESTY_RECALL = 0.9
COVERAGE_OF = {"routes": "routes"}  # scored category -> coverage category that should warn


def honesty(repos: list[JSON]) -> JSON:
    """Does Evident fail honestly? Among repos where real recall is below 90%, how many did
    coverage flag (something unresolved, or a gap)? An unflagged one is a silent miss: the
    dangerous kind, because the output looks complete."""
    out: JSON = {}
    for cat, cov_cat in COVERAGE_OF.items():
        missed, silent = [], []
        for r in repos:
            s, c = r["categories"].get(cat), r.get("coverage", {}).get(cov_cat)
            if not s or c is None or s["tp"] + s["fn"] == 0 or s["recall"] >= HONESTY_RECALL:
                continue
            missed.append(r["repo"])
            if c["resolved"] == c["discovered"] and not c.get("gaps"):
                silent.append(r["repo"])
        out[cat] = {"missed": len(missed), "flagged": len(missed) - len(silent), "silent": silent}
    return out


def score_pr(diff: JSON, labels: JSON) -> JSON:
    """Score one `evident diff --json` result against benchmark/prs/<id>/impacted.yaml
    (docs/impact-taxonomy.md, Metrics). Labels list what really breaks:
    `affected: [{id, path: [file:line, ...]}]`, ids as Evident writes them (route:..., sym:...).

    - recall: labelled items reported at any confidence
    - precision: high/medium items the labels confirm (low items are possibilities, not claims)
    - path quality: of correctly reported items with a labelled path, the share whose evidence
      path matches hop for hop
    - unknown rate: changed symbols with at least one unknown relationship
    """
    rows = diff.get("results", [])
    reported = {r["id"]: r for r in rows if r.get("type") in ("route", "affected") and r.get("id")}
    truth = {a["id"]: a for a in labels.get("affected", [])}
    # Scorer v0.2 (fixed after v0.1; docs/benchmark-methodology.md §7): a route or symbol the
    # change itself edits is reported as `changed`, so it counts as found and, when labelled,
    # as a confirmed claim. Module-level callers (`module:`) and, since v0.5, module-level
    # objects (kind binding) have no label vocabulary and aren't scored either way.
    # Since v0.6 the same holds for a route the change removes (`removed`, with its id).
    edited = {r["id"]: r for r in rows if r.get("type") in ("changed", "removed") and r.get("id")}
    for i, r in edited.items():
        reported.setdefault(i, r)
    claims = {
        i
        for i, r in reported.items()
        if not i.startswith("module:")
        and (r.get("attrs") or {}).get("kind") != "binding"
        and (
            (r.get("attrs") or {}).get("confidence") in ("high", "medium")
            or (i in edited and i in truth)
        )
    }
    found = set(reported) & set(truth)
    with_path = [i for i in found if truth[i].get("path")]
    exact = [i for i in with_path if reported[i].get("evidence") == truth[i]["path"]]
    changed = {r["id"] for r in rows if r.get("type") == "changed" and r.get("id")}
    unknown_from = {r["id"] for r in rows if r.get("type") == "unknown"}

    def ratio(n: int, d: int) -> float | None:
        return round(n / d, 4) if d else None

    return {
        "recall": ratio(len(found), len(truth)),
        "precision": ratio(len(claims & set(truth)), len(claims)),
        "pathQuality": ratio(len(exact), len(with_path)),
        "unknownRate": ratio(len(changed & unknown_from), len(changed)),
        "missed": sorted(set(truth) - set(reported)),
        "falseClaims": sorted(claims - set(truth)),
    }


def _held_out_table(report: JSON) -> str:
    lines = [
        "| Category | Repos | Items | Precision (95% CI) | Recall (95% CI) | Strict P / R | "
        "Median F1 | Worst F1 | Perfect repos |",
        "| --- | --: | --: | --: | --: | --: | --: | --: | --: |",
    ]
    for cat, r in report.items():
        p, q = (
            f"{r[m]['value']:.1%} ({r[m]['low']:.1%} to {r[m]['high']:.1%})"
            for m in ("precision", "recall")
        )
        hard = f"{r['precision']['strict']:.1%} / {r['recall']['strict']:.1%}"
        lines.append(
            f"| {cat} | {r['repos']} | {r['items']} | {p} | {q} | {hard} | {r['f1Median']:.1%} | "
            f"{r['f1Worst']:.1%} | {r['perfectRepos']} |"
        )
    return "\n".join(lines)


def regressions(current: JSON, baseline: JSON) -> list[str]:
    out = []
    for cat, cur in current["categories"].items():
        base = baseline.get("categories", {}).get(cat)
        if not base:
            continue
        for metric in ("precision", "recall"):
            drop = (base[metric] - cur[metric]) * 100
            if drop > GATE_POINTS:
                out.append(f"{cat} {metric}: {base[metric]:.1%} -> {cur[metric]:.1%}")
    return out


def _table(summary: JSON) -> str:
    lines = [
        "| Category | Precision | Recall | F1 | Hallucination | TP/FP/FN |",
        "| --- | --: | --: | --: | --: | --: |",
    ]
    for cat, s in summary["categories"].items():
        lines.append(
            f"| {cat} | {s['precision']:.1%} | {s['recall']:.1%} | {s['f1']:.1%} | "
            f"{s['hallucinationRate']:.1%} | {s['tp']}/{s['fp']}/{s['fn']} |"
        )
    return "\n".join(lines)


HISTORY_METRICS = ("precision", "recall", "f1", "hallucinationRate")


def history_entry(summary: JSON, evident_sha: str | None, date: str) -> JSON:
    return {
        "date": date,
        "evidentSha": evident_sha,
        "engineVersion": summary.get("engineVersion"),
        "repos": len(summary["repos"]),
        "coverage": {k: v["ratio"] for k, v in summary.get("coverage", {}).items()},
        "categories": {
            cat: {m: s[m] for m in HISTORY_METRICS} for cat, s in summary["categories"].items()
        },
    }


def append_history(path: Path, summary: JSON, evident_sha: str | None) -> None:
    """One point per run; a rerun on the same Evident commit replaces its point."""
    try:
        data: JSON = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"runs": []}
    today = datetime.now(UTC).date().isoformat()
    entry = history_entry(summary, evident_sha, today)
    runs = [
        r for r in data.get("runs", []) if not evident_sha or r.get("evidentSha") != evident_sha
    ]
    data["runs"] = [*runs, entry]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="evident-bench", description=__doc__)
    ap.add_argument("--repo", action="append", help="only this repo name (repeatable)")
    ap.add_argument("--baseline", type=Path, help="fail on a >2 point drop against this file")
    ap.add_argument("--write", type=Path, help="write the summary JSON here")
    ap.add_argument("--verbose", action="store_true", help="list misses and extras per repo")
    ap.add_argument(
        "--history",
        type=Path,
        help="append this run to a history file (the /benchmarks chart)",
    )
    ap.add_argument("--held-out", action="store_true", help="score the held-out repos")
    args = ap.parse_args(argv)
    root = repo_root()
    results = []
    failed: list[str] = []
    for repo in _repos(root, args.held_out):
        if args.repo and repo["name"] not in args.repo:
            continue
        try:
            res = run_repo(root, repo, args.held_out)
        except AnalysisError as exc:
            failed.append(f"{repo['owner']}/{repo['name']}: {exc}")
            print(f"FAILED {failed[-1]}", file=sys.stderr)
            continue
        if res is not None:
            results.append(res)
            print(f"scored {res['repo']} in {res['seconds']}s", file=sys.stderr)
    if not results:
        print("no labelled repos found", file=sys.stderr)
        return 2
    summary = summarise(results)
    print(_table(summary))
    if args.held_out:
        summary["heldOut"] = held_out_report(summary["repos"])
        summary["evidentSha"] = local_head(root)
        print("\n" + _held_out_table(summary["heldOut"]))
    summary["honesty"] = honesty(summary["repos"])
    for cat, h in summary["honesty"].items():
        print(
            f"\nHonesty ({cat}): coverage flagged {h['flagged']} of {h['missed']} repos with "
            f"recall < {HONESTY_RECALL:.0%}; silent misses: {', '.join(h['silent']) or 'none'}"
        )
    if args.verbose:
        for r in summary["repos"]:
            print(f"\n## {r['repo']}")
            for kind in ("misses", "extras"):
                for cat, keys in r[kind].items():
                    for k in keys:
                        print(f"  {kind[:-2] if kind == 'misses' else 'extra'} {cat}: {k}")
    if args.write and not failed:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    if args.history and not failed:
        append_history(args.history, summary, local_head(root))
    if failed:
        print(
            f"{len(failed)} repo(s) could not be analysed; not trusting these numbers",
            file=sys.stderr,
        )
        return 3
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        print("\n" + coverage_trend(summary, baseline))
        problems = regressions(summary, baseline)
        for p in problems:
            print(f"REGRESSION {p}", file=sys.stderr)
        return 1 if problems else 0
    return 0


def run() -> None:
    sys.exit(main())
