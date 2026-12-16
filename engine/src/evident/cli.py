"""`evident` command line. Summary-first output for humans and agents; --json for machines."""

from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from evident import __version__, gitdiff, viewer
from evident import share as sharing
from evident.analyze import analyze
from evident.cache import load_manifest
from evident.coverage import lines as coverage_lines
from evident.impact import DEPTH, MANY_RECEIVERS, impact
from evident.models import JSON, AnalysisError, CommandResult, Graph, ResultItem, UsageError
from evident.query import (
    TRACE_EDGES,
    GraphIndex,
    filter_findings,
    find_access,
    find_route,
    finding_item,
    hop_item,
    neighbours,
    resolve_targets,
    walk,
)
from evident.repo import local_dirty, local_head
from evident.report import render_markdown
from evident.risk import RiskInput, assess
from evident.risk.reasons import RANK
from evident.risk.rules import dead_ends as risk_dead_ends
from evident.risk.rules import orphans as risk_orphans

EXIT_OK, EXIT_MATCH, EXIT_USAGE, EXIT_ERROR = 0, 1, 2, 3
DEFAULT_LIMIT = 20
# What a level rests on, said next to it: "we found this" and "we can't rule this out" aren't
# the same answer.
BASIS = {
    "impact": " Based on impact Evident found.",
    "unknown": " Evident found no certain impact, but couldn't rule it out: see the reasons.",
}
# Same basis, with dependents listed below: "no certain impact" would contradict them.
REACHES = " Evident found code this reaches, but the level rests on what it couldn't verify: see the reasons."  # noqa: E501


def _positive(value: str) -> int:
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return n


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the versioned JSON envelope")
    common.add_argument(
        "--limit", type=_positive, default=DEFAULT_LIMIT, help="max results (default 20)"
    )
    common.add_argument("--depth", type=_positive, default=None, help="max hops from the target")
    common.add_argument("--no-llm", action="store_true", help="skip LLM grouping (fully offline)")
    common.add_argument(
        "--repo", default=".", metavar="PATH|URL", help="repo to query (default: current folder)"
    )

    p = argparse.ArgumentParser(
        prog="evident",
        description="Evidence-backed architecture maps: routes, middleware, models and services, "
        "each linked to the line that proves it. JS/TS and Python. Static and read-only: never "
        "runs repo code; writes only inside .evident/.",
        epilog="Exit codes: 0 ok, 1 findings or no match, 2 usage error, 3 analysis error.",
    )
    p.add_argument("--version", action="version", version=f"evident {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="<command>")

    a = sub.add_parser("analyze", parents=[common], help="build or refresh the graph")
    a.add_argument("target", nargs="?", default=None, metavar="PATH|URL")

    t = sub.add_parser(
        "trace", parents=[common], help="route -> middleware -> handler -> model -> table"
    )
    t.add_argument("route", metavar='"METHOD /path"')

    i = sub.add_parser("impact", parents=[common], help="blast radius of a model, file or env var")
    i.add_argument(
        "node", metavar="NODE", help="node id, name (User, User.email, STRIPE_KEY) or file"
    )

    f = sub.add_parser("find", parents=[common], help="who reads or writes a model")
    mode = f.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reads", metavar="MODEL")
    mode.add_argument("--writes", metavar="MODEL")

    h = sub.add_parser("health", parents=[common], help="architecture findings")
    h.add_argument("--rule", action="append", help="only this rule (repeatable)")
    h.add_argument("--file", action="append", help="only findings with evidence in this file")
    h.add_argument(
        "--severity", choices=["info", "warning", "error"], default="info", help="minimum"
    )

    s = sub.add_parser("show", parents=[common], help="one node with its evidence and edges")
    s.add_argument("node_id", metavar="NODE")

    d = sub.add_parser(
        "diff",
        parents=[common],
        help="what a change touches and what it may affect, with evidence and unknowns",
    )
    d.add_argument("base", nargs="?", default="HEAD", help="base revision (default HEAD)")
    d.add_argument(
        "head",
        nargs="?",
        default=None,
        help="head revision; must be checked out (default: working tree)",
    )
    d.add_argument(
        "--fail-on",
        choices=["medium", "high", "never"],
        default="medium",
        help="exit 1 when the change risk assessment reaches this level (default medium)",
    )

    y = sub.add_parser(
        "symbol",
        parents=[common],
        help="a function, method or class: what contains it, calls it, and what it calls",
    )
    y.add_argument("name", metavar="NAME", help="process_payment, PaymentService.refund, or an id")

    e = sub.add_parser("export", parents=[common], help="architecture report (md) or graph (json)")
    e.add_argument("--format", choices=["md", "json"], default="md", dest="fmt")
    e.add_argument(
        "--out",
        metavar="FILE",
        help="write here (the only write outside .evident/, and only when asked); default stdout",
    )
    o = sub.add_parser("open", parents=[common], help="open the local map UI in the browser")
    o.add_argument("--port", type=_positive, default=0, help="port on 127.0.0.1 (default: any)")
    o.add_argument("--no-browser", action="store_true", help="print the URL, don't launch it")

    sh = sub.add_parser(
        "share", parents=[common], help="upload graph metadata (no code) for a share link"
    )
    sh.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    sh.add_argument("--ttl-days", type=_positive, default=None, help="link lifetime (max 30)")
    sh.add_argument("--api", default=None, metavar="URL", help="share server (or EVIDENT_API_URL)")
    sh.add_argument("--delete", default=None, metavar="ID", help="delete a share you created")

    return p


def _cap(items: list[ResultItem], limit: int) -> tuple[list[ResultItem], int, bool]:
    return items[:limit], len(items), len(items) > limit


SUMMARY_TYPES = ("route", "model", "service")
SUMMARY_FINDINGS = 5


def _analyze_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    """Summary-first: counts, then the top routes, models, services and findings with file:line."""
    res = analyze(args.target or args.repo, use_llm=not args.no_llm)
    g, st = res.graph, res.stats()
    counts = ", ".join(f"{v} {k}s" for k, v in sorted(st["byType"].items())) or "no nodes yet"
    summary = (
        f"Analysed {st['files']} files ({st['parsed']} parsed, {st['reused']} cached): "
        f"{counts}, {st['findings']} findings in {st['durationMs']} ms."
    )
    if g.stack and g.stack.get("adapters"):
        summary += "\n  stack: " + ", ".join(g.stack["adapters"])
    if g.stack and g.stack.get("message"):
        summary += "\n  note: " + str(g.stack["message"])
    if g.coverage:
        summary += "\n" + coverage_lines(g.coverage)
    items: list[ResultItem] = []
    per_type = max(1, min(args.limit, 10))
    for node_type in SUMMARY_TYPES:
        nodes = sorted((n for n in g.nodes if n.type == node_type), key=lambda n: n.label)
        items += [ResultItem.from_node(n) for n in nodes[:per_type]]
    findings = filter_findings(g, rules=None, files=None, min_severity="info")
    items += [finding_item(f) for f in findings[:SUMMARY_FINDINGS]]
    total = sum(st["byType"].get(t, 0) for t in SUMMARY_TYPES) + len(findings)
    return CommandResult(
        "analyze", EXIT_OK, summary, items, total, len(items) < total, repo=g.repo, stats=st
    )


def _export_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    if args.fmt == "md":
        content = render_markdown(graph)
    else:
        content = json.dumps(graph.to_dict(), indent=1) + "\n"
    query: dict[str, object] = {"format": args.fmt, "out": args.out}
    if args.out:
        out = Path(args.out)
        if out.suffix == "" or out.is_dir():
            raise UsageError(f"--out must be a file path, got {args.out!r}")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        size = len(content.encode("utf-8"))
        return CommandResult(
            "export", EXIT_OK, f"Wrote {args.fmt} export to {args.out} ({size} bytes).", query=query
        )
    if not args.json:
        print(content, end="")
    return CommandResult("export", EXIT_OK, f"{args.fmt} export printed.", query=query)


def _require(graph: Graph | None) -> Graph:
    if graph is None:
        raise AnalysisError("no graph available")
    return graph


def _trace_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    idx = GraphIndex(graph)
    route = find_route(idx, args.route)
    depth = 8 if args.depth is None else args.depth
    query = {"route": args.route, "depth": depth, "limit": args.limit}
    if route is None:
        return CommandResult("trace", EXIT_MATCH, f"No route matches {args.route!r}.", query=query)
    items = [
        hop_item(idx, h)
        for h in walk(idx, [route.id], forward=True, depth=depth, edge_types=TRACE_EDGES)
    ]
    shown, total, cut = _cap(items, args.limit)
    summary = f"{route.label}: {total - 1} hops reachable within depth {depth}."
    return CommandResult("trace", EXIT_OK, summary, shown, total, cut, query=query)


def _impact_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    idx = GraphIndex(graph)
    roots = resolve_targets(idx, args.node)
    depth = 3 if args.depth is None else args.depth
    query = {"target": args.node, "resolved": roots, "depth": depth, "limit": args.limit}
    if not roots:
        return CommandResult(
            "impact", EXIT_MATCH, f"Nothing in the graph matches {args.node!r}.", query=query
        )
    hops = [h for h in walk(idx, roots, forward=False, depth=depth) if h.depth > 0]
    items = [hop_item(idx, h) for h in hops]
    routes = sum(1 for i in items if i.type == "route")
    shown, total, cut = _cap(items, args.limit)
    summary = f"Changing {args.node} affects {total} nodes ({routes} routes) within depth {depth}."
    return CommandResult(
        "impact", EXIT_OK if items else EXIT_MATCH, summary, shown, total, cut, query=query
    )


def _find_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    op, model = ("reads", args.reads) if args.reads else ("writes", args.writes)
    depth = 6 if args.depth is None else args.depth
    items = find_access(GraphIndex(graph), model, op, depth)
    query = {op: model, "depth": depth, "limit": args.limit}
    shown, total, cut = _cap(items, args.limit)
    routes = sorted({r for i in items for r in i.routes or []})
    summary = f"{total} functions {op} {model}, reached from {len(routes)} routes."
    return CommandResult(
        "find", EXIT_OK if items else EXIT_MATCH, summary, shown, total, cut, query=query
    )


def _health_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    found = filter_findings(graph, rules=args.rule, files=args.file, min_severity=args.severity)
    items = [finding_item(f) for f in found]
    shown, total, cut = _cap(items, args.limit)
    by_sev = {s: sum(1 for f in found if f.severity == s) for s in ("error", "warning", "info")}
    detail = ", ".join(f"{n} {s}" for s, n in by_sev.items() if n)
    summary = f"{total} findings ({detail})." if total else "No findings."
    query = {"rule": args.rule, "file": args.file, "severity": args.severity, "limit": args.limit}
    return CommandResult(
        "health", EXIT_MATCH if total else EXIT_OK, summary, shown, total, cut, query=query
    )


def _show_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    idx = GraphIndex(graph)
    ids = resolve_targets(idx, args.node_id)
    query = {"node": args.node_id, "resolved": ids, "limit": args.limit}
    if not ids:
        return CommandResult("show", EXIT_MATCH, f"No node matches {args.node_id!r}.", query=query)
    if len(ids) > 1:
        items = [ResultItem.from_node(idx.nodes[i]) for i in ids]
        shown, total, cut = _cap(items, args.limit)
        return CommandResult(
            "show",
            EXIT_OK,
            f"{total} nodes match; pass an exact id.",
            shown,
            total,
            cut,
            query=query,
        )
    node = idx.nodes[ids[0]]
    edges = neighbours(idx, node.id)
    items = [ResultItem.from_node(node, attrs=node.attrs), *edges]
    shown, total, cut = _cap(items, args.limit + 1)
    conf = f"confidence {node.confidence:g}"
    summary = f"{node.type} {node.label}: {len(edges)} edges, {node.source}, {conf}."
    return CommandResult("show", EXIT_OK, summary, shown, total, cut, query=query)


def _match_symbols(graph: Graph, q: str) -> list[JSON]:
    syms = graph.symbols or []
    exact = [x for x in syms if q in (x["id"], f"{x['file']}#{x['name']}")]
    return exact or [x for x in syms if x["name"] == q or x["name"].endswith("." + q)]


def _symbol_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    """One symbol and its direct relationships, each with evidence and a status."""
    graph = _require(graph)
    query: JSON = {"symbol": args.name, "limit": args.limit}
    matches = _match_symbols(graph, args.name)
    if not matches:
        known = "" if graph.symbols is not None else " (re-run `evident analyze`)"
        return CommandResult(
            "symbol", EXIT_MATCH, f"No symbol matches {args.name!r}{known}.", query=query
        )
    if len(matches) > 1:
        rows = [_symbol_row(x) for x in matches]
        shown, total, cut = _cap(rows, args.limit)
        return CommandResult(
            "symbol", EXIT_OK, f"{total} symbols match; pass an id.", shown, total, cut, query=query
        )
    sym = matches[0]
    query["resolved"] = sym["id"]
    labels = {x["id"]: x["name"] for x in graph.symbols or []}
    rows = [_symbol_row(sym)]
    counts = {"calls": 0, "called by": 0, "unresolved": 0}
    reasons: dict[str, int] = {}
    for rel in graph.relations or []:
        out = rel["from"] == sym["id"]
        if not out and rel.get("to") != sym["id"]:
            continue
        other = rel.get("to") if out else rel["from"]
        ev = [f"{e['file']}:{e['startLine']}" for e in rel["evidence"]]
        if rel["status"] == "unresolved":
            counts["unresolved"] += 1
            reasons[rel["reason"]] = reasons.get(rel["reason"], 0) + 1
            subject = f" {rel['subject']}" if rel.get("subject") else ""
            rows.append(
                ResultItem(
                    type=rel["type"],
                    via=rel["type"],
                    direction="out",
                    message=f"unresolved ({rel['reason']}){subject}",
                    evidence=ev,
                )
            )
            continue
        if rel["type"] == "calls":
            counts["calls" if out else "called by"] += 1
        rows.append(
            ResultItem(
                id=other,
                type="symbol" if str(other).startswith("sym:") else "module",
                label=labels.get(str(other), str(other).removeprefix("module:")),
                via=rel["type"],
                direction="out" if out else "in",
                evidence=ev,
            )
        )
    if sym.get("nodeId"):  # the map layer: reads / writes / uses / handles
        idx = GraphIndex(graph)
        rows += [r for r in neighbours(idx, sym["nodeId"]) if r.via not in ("calls", "imports")]
    shown, total, cut = _cap(rows, args.limit + 1)
    parent = next(
        (
            labels.get(r["from"], r["from"])
            for r in graph.relations or []
            if r["type"] == "contains" and r.get("to") == sym["id"]
        ),
        None,
    )
    done = counts["calls"]
    seen = done + counts["unresolved"]
    unknown = ", ".join(f"{n} {r}" for r, n in sorted(reasons.items())) or "none"
    summary = (
        f"{sym['kind']} {sym['name']} ({sym['file']}:{sym['line']}, {sym['status']})"
        + (f", in {parent}" if parent else "")
        + f": calls {done}, called by {counts['called by']}; "
        + f"analysis coverage of its calls {done}/{seen}; unknown: {unknown}."
    )
    return CommandResult("symbol", EXIT_OK, summary, shown, total, cut, query=query)


def _diff_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    """Changed symbols and nodes, then impact by class (docs/impact-taxonomy.md)."""
    graph = _require(graph)
    root = Path(args.repo)
    if not root.is_dir():
        raise UsageError("diff needs a local git checkout (--repo PATH)")
    base = gitdiff.rev(root, args.base)
    head = None
    if args.head:
        head = gitdiff.rev(root, args.head)
        if head != local_head(root):
            raise UsageError(f"check out {args.head} first; diff analyses the checked-out code")
        if local_dirty(root):
            raise UsageError("uncommitted changes: omit <head> to diff against the working tree")
    change = gitdiff.changed(root, graph, base, head)
    imp = impact(
        graph,
        change.symbols,
        change.nodes,
        depth=args.depth or DEPTH,
        fields=change.fields,
        mentions=gitdiff.mentions(root, graph),
    )
    syms = {x["id"]: x for x in graph.symbols or []}
    query: JSON = {"base": base, "head": head or "working tree", "depth": args.depth or DEPTH}
    rows: list[ResultItem] = []

    def row(section: str, item_id: str | None, text: str, refs: list[str], **attrs: Any) -> None:
        rows.append(
            ResultItem(id=item_id, type=section, message=text, evidence=refs, attrs=attrs or None)
        )

    for sid in change.symbols:
        x = syms[sid]
        new = " (new)" if sid in change.added else ""
        row(
            "changed",
            sid,
            f"{x['kind']} {x['name']}{new}",
            [f"{x['file']}:{x['line']}-{x['endLine']}"],
        )
    for nid in change.nodes:
        n = next(n for n in graph.nodes if n.id == nid)
        row("changed", nid, f"{n.type} {n.label}", [e.ref for e in n.evidence[:1]])
    for d in change.removed:
        row(
            "removed",
            None,
            f"{d['name']} (deleted; line is in the base version)",
            [f"{d['file']}:{d['line']}"],
        )
    dangling = gitdiff.dangling_callers(graph, change.removed)
    facts = {p: e.facts for p, e in (load_manifest(_cache_dir(args)) or {}).items()}
    gone = gitdiff.removed_routes(root, base, change, graph, facts)
    used = gitdiff.middleware_uses(root, graph, change.symbols)
    existing = [s for s in change.symbols if s not in change.added]
    angular = gitdiff.angular_imports(graph, existing + [i.id for i in imp.affected], facts)
    case = RiskInput(change, imp, graph, dangling, gone, used, angular)
    risk = assess(case)
    risk_rows: list[ResultItem] = [
        ResultItem(
            type="risk",
            message=f"[{r.level}] {r.rule}: {r.message}",
            evidence=list(r.evidence[:5]),
            attrs={"rule": r.rule, "level": r.level},
        )
        for r in risk.reasons
    ]
    rows[:0] = risk_rows
    for n in gone:
        row(
            "removed",
            n.id,
            f"route {n.label} is no longer served (line is in the base version)",
            [n.evidence[0].ref],
            impact="removed",
            kind="route",
            method=n.attrs.get("method"),
            path=n.attrs.get("path"),
        )
    for r in dangling:
        row(
            "affected",
            r["from"],
            f"{r['from'].split('#')[-1]} still {r['type']} {r['removedSymbol']}"
            "  [high: now dangling]",
            [f"{e['file']}:{e['startLine']}" for e in r["evidence"]],
            impact="affected",
            confidence="high",
        )
    for item in imp.affected:
        why = f", via {item.reason}" if item.reason else ""
        section = "route" if item.kind == "route" else "affected"
        row(
            section,
            item.id,
            f"{item.label}  [{item.confidence}{why}]",
            item.path,
            impact="affected",
            confidence=item.confidence,
            kind=item.kind,
            **({"reason": item.reason} if item.reason else {}),
        )
    for item in imp.commands:
        row("command", item.id, f"runs with {item.label}", item.path, impact="affected",
            confidence=item.confidence)  # fmt: skip
    for item in imp.external:
        row("external", item.id, f"applications that install {item.label} may be affected",
            item.path, impact="external", confidence=item.confidence)  # fmt: skip
    for item in imp.components:
        row("component", item.id, item.label, item.path, impact="component")
    for item in imp.touches:
        row("touches", item.id, f"{item.kind} {item.label}", item.path, impact="touches")
    lone = risk_orphans(case)
    for sid in risk_dead_ends(case):
        x = syms[sid]
        row(
            "unknown",
            sid,
            f"{x['name']}: impact stops here, nothing visibly uses it  [unknown-dependents]",
            [f"{x['file']}:{x['line']}"],
            impact="unknown",
            reason="unknown-dependents",
        )
    for sid in lone:
        x = syms[sid]
        row(
            "unknown",
            sid,
            f"{x['name']}: no dependent found, so who it affects is unknown  [unknown-dependents]",
            [f"{x['file']}:{x['line']}"],
            impact="unknown",
            reason="unknown-dependents",
        )
    for r in imp.unknown:
        subject = f" {r['subject']}" if r.get("subject") else ""
        row(
            "unknown",
            r["from"],
            f"{r['from'].split('#')[-1]} {r['type']}{subject}  [{r['reason']}]",
            [f"{e['file']}:{e['startLine']}" for e in r["evidence"]],
            impact="unknown",
            reason=r["reason"],
        )
    for sid, count in imp.hubs.items():
        name = syms.get(sid, {}).get("name", sid)
        row("hub", sid, f"{name}: {count} callers, blast radius not expanded", [])

    out_calls = [
        r
        for r in graph.relations or []
        if r["type"] == "calls"
        and r["from"] in change.symbols
        and r.get("reason") != MANY_RECEIVERS  # possible, not the caller's own unknown
    ]
    resolved = sum(1 for r in out_calls if r["status"] == "resolved")
    routes = sum(1 for i in imp.affected if i.kind == "route")
    others = sum(1 for i in imp.affected if i.kind != "route")
    if not change.files:
        summary = "No changes between the base and the code being analysed."
    else:
        parts = [
            f"{len(change.symbols) + len(change.nodes)} changed"
            + (f", {len(change.removed)} removed" if change.removed else ""),
            f"affects {routes} route{'s' * (routes != 1)} "
            f"and {others} other symbol{'s' * (others != 1)}",
            f"touches {len(imp.touches)}",
            f"{len(imp.unknown) + len(lone)} unknown",
        ]
        cov = (
            f"analysis coverage: change {change.mapped}/{change.hunks} hunks mapped, "
            f"calls of changed code {resolved}/{len(out_calls)} resolved"
        )
        extra = []
        if change.formatting:
            extra.append(
                f"formatting, comments or types only: {change.formatting} of {change.hunks} hunks "
                "(the code is the same)"
            )
        if change.not_analysed:
            extra.append(f"not analysed: {', '.join(change.not_analysed[:5])}")
        if change.out_of_scope:
            extra.append(
                "out of scope (tests, bundles, skipped folders): "
                f"{len(change.out_of_scope)} file(s)"
            )
        if change.unmapped:
            extra.append(f"module-level changes: {', '.join(change.unmapped[:5])}")
        if imp.cut:
            extra.append(f"walk stopped at depth {args.depth or DEPTH}")
        verdict = f"Change risk assessment: {risk.level}."
        firm = any(i.confidence != "low" for i in imp.affected)
        verdict += REACHES if firm and risk.basis == "unknown" else BASIS.get(risk.basis, "")
        if risk.checked:
            verdict += f" Checked: {risk.checked}."
        summary = (
            verdict
            + "\n  Change impact: "
            + "; ".join(parts)
            + f".\n  {cov}"
            + "".join(f"\n  {e}" for e in extra)
        )
    query["risk"] = risk.level
    query["riskBasis"] = risk.basis
    shown, total, cut = _cap(rows, args.limit)
    threshold = {"medium": "MEDIUM", "high": "HIGH", "never": None}[args.fail_on]
    failed = threshold is not None and RANK[risk.level] >= RANK[threshold]
    return CommandResult(
        "diff", EXIT_MATCH if failed else EXIT_OK, summary, shown, total, cut, query=query
    )


def _symbol_row(sym: JSON) -> ResultItem:
    attrs: JSON = {"kind": sym["kind"], "status": sym["status"]}
    if sym.get("reason"):
        attrs["reason"] = sym["reason"]
    if sym.get("nodeId"):
        attrs["nodeId"] = sym["nodeId"]
    return ResultItem(
        id=sym["id"],
        type="symbol",
        label=sym["name"],
        attrs=attrs,
        evidence=[f"{sym['file']}:{sym['line']}-{sym['endLine']}"],
    )


def _cache_dir(args: argparse.Namespace) -> Path:
    repo = Path(args.repo)
    return (repo if repo.is_dir() else Path.cwd()) / ".evident"


def _open_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    graph = _require(graph)
    repo = Path(args.repo)
    # GitHub analyses keep no checkout; the UI loads their snippets from GitHub instead.
    root = repo.resolve() if graph.repo.host == "local" and repo.is_dir() else None
    try:
        server = viewer.start(graph, root, args.port)
    except FileNotFoundError as exc:
        raise AnalysisError(
            "the map UI isn't bundled in this install. Install a release, or build it from a "
            "clone: cd web && npm ci && npm run build:bundle"
        ) from exc
    except OSError as exc:
        raise UsageError(f"can't listen on port {args.port}: {exc.strerror}") from exc
    args.server = server
    if not args.no_browser:
        webbrowser.open(server.url)
    summary = f"Map UI at {server.url} (local only; Ctrl+C to stop)."
    return CommandResult("open", EXIT_OK, summary, query={"url": server.url})


def _share_cmd(args: argparse.Namespace, graph: Graph | None) -> CommandResult:
    cache_dir = _cache_dir(args)
    if args.delete:
        sharing.delete(args.delete, cache_dir)
        return CommandResult("share", EXIT_OK, f"Deleted share {args.delete}.")
    graph = _require(graph)
    api = sharing.api_url(args.api)
    what = (
        f"{len(graph.nodes)} nodes, {len(graph.edges)} edges and {len(graph.findings)} findings "
        "(ids, labels, paths, line numbers; no source code, no env values)"
    )
    if not args.yes:
        if args.json or not sys.stdin.isatty():
            raise UsageError("share uploads data: pass --yes to confirm")
        answer = input(f"Upload {what} to {api}? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            return CommandResult("share", EXIT_MATCH, "Not shared.")
    res = sharing.upload(graph, api, args.ttl_days, cache_dir)
    link = res.url or f"{api}/api/shares/{res.id} (no viewer URL configured on the server)"
    summary = (
        f"Shared {what}.\n  link: {link}\n  expires: {res.expires_at}\n"
        f"  delete early: evident share --delete={res.id}"
    )
    query = {"id": res.id, "url": res.url, "expiresAt": res.expires_at}
    return CommandResult("share", EXIT_OK, summary, query=query)


COMMANDS: dict[str, Callable[[argparse.Namespace, Graph | None], CommandResult]] = {
    "analyze": _analyze_cmd,
    "trace": _trace_cmd,
    "impact": _impact_cmd,
    "find": _find_cmd,
    "health": _health_cmd,
    "show": _show_cmd,
    "symbol": _symbol_cmd,
    "diff": _diff_cmd,
    "export": _export_cmd,
    "open": _open_cmd,
    "share": _share_cmd,
}


def render(result: CommandResult) -> str:
    lines = [result.summary]
    for r in result.results:
        indent = "  " * (1 + (r.depth or 0))
        head = r.severity or r.type or ""
        text = r.message or r.label or r.id or ""
        via = (
            f" [{r.direction + ' ' if r.direction else ''}{r.via}{' ' + r.op if r.op else ''}]"
            if r.via
            else ""
        )
        doubt = (
            f" ~inferred {r.confidence:.2f}"
            if r.source == "inferred" and r.confidence is not None
            else ""
        )
        where = f"  {', '.join(r.evidence[:3])}" if r.evidence else ""
        routes = f"  <- {', '.join(r.routes)}" if r.routes else ""
        lines.append(f"{indent}{head:<10} {text}{via}{doubt}{where}{routes}")
    if result.truncated:
        lines.append(f"  ... {result.total - len(result.results)} more (raise --limit)")
    if st := result.stats:
        lines.append(f"  graph: {st['graphPath']} (cache {st['cache']}, llm {st['llm']})")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(
                encoding="utf-8", errors="replace"
            )  # Windows consoles default to cp1252
    args = build_parser().parse_args(argv)
    try:
        graph = None
        if args.command != "analyze" and not (args.command == "share" and args.delete):
            # Queries refresh incrementally first, so answers never come from a stale graph.
            graph = analyze(args.repo, use_llm=not args.no_llm).graph
        result = COMMANDS[args.command](args, graph)
        if graph is not None:
            result.repo = graph.repo
    except UsageError as exc:
        result = CommandResult(args.command, EXIT_USAGE, f"Usage error: {exc}", error=str(exc))
    except AnalysisError as exc:
        result = CommandResult(args.command, EXIT_ERROR, f"Analysis failed: {exc}", error=str(exc))
    if args.json:
        print(json.dumps(result.to_dict(), separators=(",", ":")))
    elif args.command == "export" and not result.error and not args.out:
        pass  # the export itself went to stdout; keep it clean for piping
    else:
        print(render(result), file=sys.stderr if result.error else sys.stdout)
    server = getattr(args, "server", None)
    if server is not None:
        _serve_until_interrupted(server)
    return result.exit_code


def _serve_until_interrupted(server: viewer.Viewer) -> None:
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


def run() -> None:
    sys.exit(main())
