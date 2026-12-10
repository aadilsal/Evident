"""One function per rule. Each reads the change, its impact and the graph, and returns reasons
with evidence. Boring on purpose: every condition is something a reviewer can check."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from evident.gitdiff import Change
from evident.impact import CONSTRUCTORS, Impact
from evident.models import JSON, Graph
from evident.risk.reasons import Reason

COVERAGE_FLOOR = 0.9
MIGRATION = re.compile(r"(^|/)(migrations|alembic/versions)/|\.sql$")
SHOWN = 5


@dataclass
class RiskInput:
    change: Change
    impact: Impact
    graph: Graph
    dangling: list[JSON]


@cache
def categories() -> dict[str, list[str]]:
    data: dict[str, list[str]] = json.loads(
        files("evident.risk").joinpath("categories.json").read_text("utf-8")
    )
    return {k: v for k, v in data.items() if not k.startswith("_")}


def _names(items: list[str]) -> str:
    more = f" and {len(items) - SHOWN} more" if len(items) > SHOWN else ""
    return ", ".join(items[:SHOWN]) + more


def dangling_reference(x: RiskInput) -> list[Reason]:
    """A removed symbol that code still imports or calls: it will fail at runtime."""
    by_symbol: dict[str, list[JSON]] = {}
    for r in x.dangling:
        by_symbol.setdefault(r["removedSymbol"], []).append(r)
    return [
        Reason(
            "dangling-reference",
            "HIGH",
            f"{name} was removed, but code still uses it: "
            + _names(sorted({r["from"].split("#")[-1].removeprefix("module:") for r in refs})),
            tuple(f"{e['file']}:{e['startLine']}" for r in refs for e in r["evidence"]),
        )
        for name, refs in sorted(by_symbol.items())
    ]


def unknown_path(x: RiskInput) -> list[Reason]:
    """Unknown relationships in the changed code, or impact reached through one: never LOW."""
    out: list[Reason] = []
    if x.impact.unknown:
        reasons = sorted({r["reason"] for r in x.impact.unknown})
        out.append(
            Reason(
                "unknown-path",
                "MEDIUM",
                f"{len(x.impact.unknown)} relationship(s) of the changed code can't be followed "
                f"({', '.join(reasons)}): impact beyond them is unknown",
                tuple(
                    f"{e['file']}:{e['startLine']}" for r in x.impact.unknown for e in r["evidence"]
                ),
            )
        )
    possible = [i for i in x.impact.affected if i.reason]
    if possible:
        out.append(
            Reason(
                "unknown-path",
                "MEDIUM",
                f"possible impact through an unresolved hop: {_names([i.label for i in possible])} "
                f"({possible[0].reason})",
                tuple(ref for i in possible for ref in i.path[:1]),
            )
        )
    return out


def orphans(x: RiskInput) -> list[str]:
    """Changed symbols with no dependent Evident could find. New ones are expected to have none;
    anything else is used by something Evident can't see, whatever its name starts with."""
    return [sid for sid in x.impact.orphans if sid not in x.change.added]


def dead_ends(x: RiskInput) -> list[str]:
    """Where impact stopped at a method or nested function nothing visibly uses. Those are
    never entry points on their own, so the chain goes on somewhere Evident can't see. A
    top-level function is a plausible entry point (a CLI command, a script, a library API), so
    a chain ending there isn't flagged. Constructors are reached through their class."""
    syms = {s["id"]: s for s in x.graph.symbols or []}
    return [
        sid
        for sid in x.impact.dead_ends
        if sid in syms
        and syms[sid]["kind"] in ("method", "function")
        and "." in syms[sid]["name"]
        and syms[sid]["name"].rsplit(".", 1)[-1] not in CONSTRUCTORS
    ]


def unknown_dependents(x: RiskInput) -> list[Reason]:
    """No caller, reference or route was found for changed public code. That isn't "nothing
    uses it" (a missing name isn't known to be absent): who depends on it is unknown."""
    syms = {s["id"]: s for s in x.graph.symbols or []}
    out = []
    lone = orphans(x)
    if lone:
        names = [syms[s]["name"] for s in lone]
        out.append(
            Reason(
                "unknown-dependents",
                "MEDIUM",
                f"no dependent found for changed code: {_names(names)}. It may be registered, "
                "exported or wired in a way Evident doesn't read, so who it affects is unknown",
                tuple(f"{syms[s]['file']}:{syms[s]['line']}" for s in lone[:SHOWN]),
            )
        )
    ends = dead_ends(x)
    if ends:
        names = [syms[s]["name"] for s in ends]
        out.append(
            Reason(
                "unknown-dependents",
                "MEDIUM",
                f"impact stops at code nothing visibly uses: {_names(names)}. What depends on "
                "it beyond that point is unknown",
                tuple(f"{syms[s]['file']}:{syms[s]['line']}" for s in ends[:SHOWN]),
            )
        )
    return out


def truncated_impact(x: RiskInput) -> list[Reason]:
    """Evident stopped following callers on purpose (a hub, or the depth limit). It didn't see
    what is past that point, so it can't say nothing there is affected."""
    syms = {s["id"]: s for s in x.graph.symbols or []}

    def at(ids: list[str]) -> tuple[str, ...]:
        return tuple(f"{syms[i]['file']}:{syms[i]['line']}" for i in ids[:SHOWN] if i in syms)

    def name(i: str) -> str:
        return str(syms[i]["name"]) if i in syms else i.split("#")[-1]

    out = []
    if x.impact.hubs:
        hubs = [f"{name(i)} ({n} callers)" for i, n in x.impact.hubs.items()]
        out.append(
            Reason(
                "truncated-impact",
                "MEDIUM",
                f"too widely used to follow every caller: {_names(hubs)}",
                at(list(x.impact.hubs)),
            )
        )
    if x.impact.cut:
        out.append(
            Reason(
                "truncated-impact",
                "MEDIUM",
                "impact goes further than Evident followed it, past "
                f"{_names([name(i) for i in x.impact.cut])}",
                at(x.impact.cut),
            )
        )
    return out


def startup_impact(x: RiskInput) -> list[Reason]:
    """The change runs while the app starts (a service built at import, a setup call in main).
    No route has to use it for a failure there to take every route down."""
    if not x.impact.startup:
        return []
    files = [i.label.removeprefix("module ") for i in x.impact.startup]
    return [
        Reason(
            "startup-impact",
            "MEDIUM",
            f"runs when the app starts, from {_names(files)}",
            tuple(i.path[0] for i in x.impact.startup[:SHOWN]),
        )
    ]


def public_entry_point(x: RiskInput) -> list[Reason]:
    """A route's behaviour may change: an API consumer sees this change."""
    routes = [i for i in x.impact.affected if i.kind == "route" and i.confidence != "low"]
    changed = [n for n in x.change.nodes if n.startswith("route:")]
    names = sorted({*(i.label for i in routes), *(n.removeprefix("route:") for n in changed)})
    if not names:
        return []
    return [
        Reason(
            "public-entry-point",
            "MEDIUM",
            f"affects {len(names)} route(s): {_names(names)}",
            tuple(routes[0].path) if routes else (),
        )
    ]


def low_coverage(x: RiskInput) -> list[Reason]:
    """Evident can't call a change LOW when it barely sees it: changed code it couldn't map, or
    changed files in languages it doesn't parse. (Unresolved calls are `unknown-path`'s.)"""
    c = x.change
    gaps = []
    if c.hunks and c.mapped / c.hunks < COVERAGE_FLOOR:
        gaps.append(f"{c.mapped}/{c.hunks} changed hunks mapped")
    if c.unparsed_source:
        gaps.append(f"{len(c.unparsed_source)} changed file(s) in languages Evident doesn't parse")
    if not gaps:
        return []
    return [
        Reason(
            "low-coverage",
            "MEDIUM",
            "analysis coverage of this change is too low to call it LOW: " + "; ".join(gaps),
            tuple(c.unmapped[:SHOWN]) + tuple(c.unparsed_source[:SHOWN]),
        )
    ]


def database_impact(x: RiskInput) -> list[Reason]:
    """Models, migrations or queries changed. Destructive-migration detection (HIGH) is later."""
    models = sorted(n.removeprefix("model:") for n in x.change.nodes if n.startswith("model:"))
    migrations = [f.path for f in x.change.files if MIGRATION.search(f.path) and not f.formatting]
    touched = [i for i in x.impact.touches if i.kind == "model"]
    parts = []
    if models:
        parts.append(f"model(s) changed: {_names(models)}")
    if migrations:
        parts.append(f"migration(s) changed: {_names(migrations)}")
    if touched:
        parts.append(f"changed code reads or writes {_names([i.label for i in touched])}")
    if not parts:
        return []
    evidence = tuple(ref for i in touched for ref in i.path) + tuple(migrations[:SHOWN])
    return [Reason("database-impact", "MEDIUM", "; ".join(parts), evidence)]


def sensitive_service(x: RiskInput) -> list[Reason]:
    """Payment or auth code paths: the changed code uses them, or changed middleware checks auth."""
    slug_to_cat = {s: cat for cat, slugs in categories().items() for s in slugs}
    hits = []
    for i in x.impact.touches:
        cat = slug_to_cat.get(i.id.removeprefix("service:")) if i.kind == "service" else None
        if cat:
            hits.append((cat, i.label, i.path))
    for nid in x.change.nodes:
        node = next((n for n in x.graph.nodes if n.id == nid), None)
        if node is not None and node.type == "middleware" and node.attrs.get("checksAuth"):
            hits.append(("auth", node.label, [e.ref for e in node.evidence[:1]]))
    return [
        Reason("sensitive-service", "MEDIUM", f"{cat} code path: {label}", tuple(path))
        for cat, label, path in sorted(hits, key=lambda h: (h[0], h[1]))
    ]


def blast_radius(x: RiskInput) -> list[Reason]:
    """How many entry points the change reaches, by confidence. Context, not a threshold."""
    routes = [i for i in x.impact.affected if i.kind == "route"]
    if not routes:
        return []
    by_conf = {c: sum(1 for i in routes if i.confidence == c) for c in ("high", "medium", "low")}
    detail = ", ".join(f"{n} {c}" for c, n in by_conf.items() if n)
    return [
        Reason("blast-radius", "INFO", f"affected entry points: {len(routes)} route(s) ({detail})")
    ]


RULES: tuple[Callable[[RiskInput], list[Reason]], ...] = (
    dangling_reference,
    unknown_path,
    unknown_dependents,
    truncated_impact,
    startup_impact,
    public_entry_point,
    low_coverage,
    database_impact,
    sensitive_service,
    blast_radius,
)
