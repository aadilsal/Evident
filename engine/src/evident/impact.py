"""Change impact over the evidence graph (docs/impact-taxonomy.md).

Pure: graph + changed symbols/nodes in, classified impact out. Two directions, never mixed:
*affected* follows dependents backwards (callers, then routes); *touches* is what the changed
code uses, one hop forwards. Every item carries the path it was reached through, every hop
with evidence, and anything reached through an unresolved relationship stays low confidence.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from evident.models import JSON, Edge, Graph
from evident.query import GraphIndex, dependent_and_dependency

DEPTH = 4
HUB = 25  # callers above this: report the count, don't expand (format_date, logger, db)
ROUTE_EDGES = frozenset({"calls", "handles", "reads", "writes"})
TOUCH_EDGES = frozenset({"reads", "writes", "uses"})
RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass
class Item:
    id: str
    label: str
    kind: str  # route | symbol | module | model | service | envVar | component
    confidence: str  # high | medium | low
    path: list[str]  # evidence refs, from this item down to the change
    reason: str | None = None  # why it's low: the unknown on the path

    def to_dict(self) -> JSON:
        out: JSON = {"id": self.id, "label": self.label, "kind": self.kind}
        out["confidence"] = self.confidence
        out["path"] = self.path
        if self.reason:
            out["reason"] = self.reason
        return out


@dataclass
class Impact:
    changed: list[JSON] = field(default_factory=list)
    affected: list[Item] = field(default_factory=list)
    touches: list[Item] = field(default_factory=list)
    components: list[Item] = field(default_factory=list)
    unknown: list[JSON] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)  # changed, but no dependent was found
    dead_ends: list[str] = field(default_factory=list)  # affected, but nothing visibly uses them
    hubs: dict[str, int] = field(default_factory=dict)
    cut: bool = False  # the walk stopped at the depth limit somewhere


def _ref(ev: JSON) -> str:
    return f"{ev['file']}:{ev['startLine']}"


def _edge_ref(e: Edge) -> str:
    return e.evidence[0].ref.split("-")[0] if e.evidence else ""


def _better(a: Item | None, conf: str, path: list[str]) -> bool:
    return a is None or (RANK[conf], -len(path)) > (RANK[a.confidence], -len(a.path))


def impact(
    graph: Graph,
    symbol_ids: list[str],
    node_ids: list[str] | None = None,
    *,
    depth: int = DEPTH,
    hub: int = HUB,
) -> Impact:
    out = Impact()
    syms = {s["id"]: s for s in graph.symbols or []}
    rels = graph.relations or []
    callers: dict[str, list[tuple[str, JSON]]] = {}
    callees: dict[str, list[tuple[str, JSON]]] = {}
    parent: dict[str, tuple[str, JSON]] = {}
    for r in rels:
        if r["status"] != "resolved":
            continue
        ev = r["evidence"][0]
        own_module = (
            r["type"] == "references"
            and r["from"] == "module:" + ev["file"]
            and str(r.get("to", "")).startswith(f"sym:{ev['file']}#")
        )
        if own_module and not _on_route_line(graph, ev):
            continue  # `module.exports = { f }` exposes f; it doesn't use it
        if r["type"] in ("calls", "references"):  # a handler registered by reference is used
            callers.setdefault(r["to"], []).append((r["from"], ev))
            if r["type"] == "calls":
                callees.setdefault(r["from"], []).append((r["to"], ev))
        elif r["type"] == "contains":
            parent[r["to"]] = (r["from"], ev)
    changed = [s for s in symbol_ids if s in syms]
    idx = GraphIndex(graph)
    # A call or reference on a route's registration line makes that route a dependent:
    # `router.get('/user', auth.user)` registers auth.user without calling it.
    # Only the registration itself: its first line, or its whole span when no handler was
    # resolved (a decorated handler's span is its body, and calls there aren't registrations).
    route_spans: dict[str, list[tuple[int, int, str, str, str]]] = {}
    for n in graph.nodes:
        if n.type == "route":
            for rev in n.evidence:
                end = rev.end_line if not n.attrs.get("handlerRef") else rev.start_line
                route_spans.setdefault(rev.file, []).append(
                    (rev.start_line, end, n.id, n.label, rev.ref.split("-")[0])
                )
    bridged: dict[str, Item] = {}

    def label(sid: str) -> str:
        if sid in syms:
            return str(syms[sid]["name"])
        return "module " + sid.removeprefix("module:")

    # Affected, symbol layer: callers, backwards, through resolved calls only.
    seeds: list[tuple[str, int, list[str], str, str | None]] = [
        (s, 0, [], "high", None) for s in changed
    ]
    possible = _possible_seeds(graph, syms, changed)
    seeds += possible
    found: dict[str, Item] = {}
    for sid, _, path, conf, reason in possible:  # the binding's callers are possible themselves
        kind = "module" if sid.startswith("module:") else "symbol"
        found.setdefault(sid, Item(sid, label(sid), kind, conf, path, reason))
    queue = deque(seeds)
    expanded: set[str] = set()
    dead_end_candidates: list[str] = []
    while queue:
        sid, d, path, conf, reason = queue.popleft()
        if sid in expanded:
            continue
        expanded.add(sid)
        ups = callers.get(sid, [])
        if not ups and sid not in changed and not sid.startswith("module:") and reason is None:
            dead_end_candidates.append(sid)
        if len(ups) > hub:
            out.hubs[sid] = len(ups)
            continue
        if d >= depth:
            out.cut = out.cut or bool(ups)
            continue
        for caller, ev in ups:
            hop_conf = conf if conf == "low" else ("high" if d == 0 else "medium")
            new_path = [_ref(ev), *path]
            for start, end, rid, rlabel, at in route_spans.get(ev["file"], []):
                route_path = new_path if new_path[0] == at else [at, *new_path]
                if start <= ev["startLine"] <= end and _better(
                    bridged.get(rid), hop_conf, route_path
                ):
                    bridged[rid] = Item(rid, rlabel, "route", hop_conf, route_path, reason)
            if caller in changed:
                continue
            if _better(found.get(caller), hop_conf, new_path):
                kind = "module" if caller.startswith("module:") else "symbol"
                found[caller] = Item(caller, label(caller), kind, hop_conf, new_path, reason)
            queue.append((caller, d + 1, new_path, hop_conf, reason))

    # Affected, map layer: from every affected or changed function/model node up to routes.
    starts: list[tuple[str, list[str], str, str | None, int]] = []
    for sid in changed:
        if syms[sid].get("nodeId"):
            starts.append((syms[sid]["nodeId"], [], "high", None, 0))
    for item in found.values():
        node = syms.get(item.id, {}).get("nodeId")
        if node:
            starts.append((node, item.path, item.confidence, item.reason, len(item.path)))
    starts += [(n, [], "high", None, 0) for n in node_ids or [] if n in idx.nodes]
    routes: dict[str, Item] = {}
    for node, path, conf, reason, hops in starts:
        _walk_to_routes(idx, node, path, conf, reason, hops, depth, routes, out)
    for rid, item in bridged.items():  # the map layer's path, when it found one, is richer
        routes.setdefault(rid, item)
    out.affected = sorted(
        [*routes.values(), *found.values()],
        key=lambda i: (-RANK[i.confidence], i.kind != "route", len(i.path), i.label),
    )

    # Touches: what the changed code uses, one hop forwards.
    touch: dict[str, Item] = {}
    for sid in changed:
        for callee, ev in callees.get(sid, []):
            if callee not in changed:
                touch.setdefault(callee, Item(callee, label(callee), "symbol", "high", [_ref(ev)]))
        node = syms[sid].get("nodeId")
        for e in idx.outgoing.get(node, []) if node else []:
            if e.type in TOUCH_EDGES and e.dst in idx.nodes:
                n = idx.nodes[e.dst]
                touch.setdefault(n.id, Item(n.id, n.label, n.type, "high", [_edge_ref(e)]))
    out.touches = sorted(touch.values(), key=lambda i: (i.kind, i.label))

    # Components: what contains each change (named once, not expanded).
    comps: dict[str, Item] = {}
    for sid in changed:
        if sid in parent and parent[sid][0] not in changed:
            pid, ev = parent[sid]
            comps.setdefault(pid, Item(pid, label(pid), "component", "high", [_ref(ev)]))
    out.components = sorted(comps.values(), key=lambda i: i.label)

    # Dead ends: the walk stopped at code nothing visibly uses and that isn't an entry point.
    for sid in dead_end_candidates:
        node = syms.get(sid, {}).get("nodeId")
        attached = node and any(
            e.type in ("handles", "guards")
            for e in idx.incoming.get(node, []) + idx.outgoing.get(node, [])
        )
        if not attached:
            out.dead_ends.append(sid)

    # Orphans: changed code with no dependent Evident could find. Not "nothing uses it":
    # who uses it is unknown (docs/impact-taxonomy.md).
    for sid in changed:
        node = syms[sid].get("nodeId")
        attached = node and any(
            e.type in ("handles", "guards")
            for e in idx.incoming.get(node, []) + idx.outgoing.get(node, [])
        )
        if not callers.get(sid) and not attached:
            out.orphans.append(sid)

    # Unknown: relationships of the changed code that Evident can't follow.
    out.unknown = [r for r in rels if r["status"] == "unresolved" and r["from"] in changed]
    return out


def _on_route_line(graph: Graph, ev: JSON) -> bool:
    return any(
        n.type == "route" and e.file == ev["file"] and e.start_line == ev["startLine"]
        for n in graph.nodes
        for e in n.evidence
    )


def _possible_seeds(
    graph: Graph, syms: dict[str, JSON], changed: list[str]
) -> list[tuple[str, int, list[str], str, str | None]]:
    """A changed factory makes its callable binding possibly affected, and with it whoever
    calls that binding: those calls are unresolved (dynamic-definition), so it stays low."""
    seeds: list[tuple[str, int, list[str], str, str | None]] = []
    bindings = [s for s in syms.values() if s.get("factory") in changed]
    for b in bindings:
        reason = f"dynamic-definition: {b['name']} is made by {syms[b['factory']]['name']}"
        for r in graph.relations or []:
            if (
                r["status"] == "unresolved"
                and r.get("reason") == "dynamic-definition"
                and r.get("subject") == b["name"]
                and r["from"] not in changed
            ):
                seeds.append((r["from"], 1, [_ref(r["evidence"][0])], "low", reason))
    return seeds


def _walk_to_routes(
    idx: GraphIndex,
    start: str,
    path: list[str],
    conf: str,
    reason: str | None,
    hops: int,
    depth: int,
    routes: dict[str, Item],
    out: Impact,
) -> None:
    queue = deque([(start, path, hops)])
    seen = {start}
    while queue:
        node, p, h = queue.popleft()
        if h >= depth + 1:
            out.cut = True
            continue
        for e in idx.incoming.get(node, []) + idx.outgoing.get(node, []):
            if e.type not in ROUTE_EDGES:
                continue
            dependent, dependency = dependent_and_dependency(e)
            if dependency != node or dependent in seen or dependent not in idx.nodes:
                continue
            seen.add(dependent)
            new_path = [_edge_ref(e), *p]
            n = idx.nodes[dependent]
            if n.type == "route":
                calls_hops = h + (0 if e.type == "handles" else 1)
                c = conf if conf == "low" else ("high" if calls_hops <= 1 else "medium")
                if _better(routes.get(n.id), c, new_path):
                    routes[n.id] = Item(n.id, n.label, "route", c, new_path, reason)
                continue
            queue.append((dependent, new_path, h + (0 if e.type == "handles" else 1)))
