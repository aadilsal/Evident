"""Change impact over the evidence graph (docs/impact-taxonomy.md).

Pure: graph + changed symbols/nodes in, classified impact out. Two directions, never mixed:
*affected* follows dependents backwards (callers, then routes); *touches* is what the changed
code uses, one hop forwards. Every item carries the path it was reached through, every hop
with evidence, and anything reached through an unresolved relationship stays low confidence.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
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
    startup: list[Item] = field(default_factory=list)  # app modules that run the change on import
    cut: list[str] = field(default_factory=list)  # ids with callers past the depth limit


def _ref(ev: JSON) -> str:
    return f"{ev['file']}:{ev['startLine']}"


def _edge_ref(e: Edge) -> str:
    return f"{e.evidence[0].file}:{e.evidence[0].start_line}" if e.evidence else ""


def _better(a: Item | None, conf: str, path: list[str]) -> bool:
    return a is None or (RANK[conf], -len(path)) > (RANK[a.confidence], -len(a.path))


def impact(
    graph: Graph,
    symbol_ids: list[str],
    node_ids: list[str] | None = None,
    *,
    depth: int = DEPTH,
    hub: int = HUB,
    fields: dict[str, set[str]] | None = None,
    mentions: Callable[[str, set[str]], bool] | None = None,
) -> Impact:
    """`fields` names the fields that changed in a model, when that's all that changed, and
    `mentions` says whether a function's code names one of them."""
    out = Impact()
    syms = {s["id"]: s for s in graph.symbols or []}
    rels = graph.relations or []
    built: set[tuple[str, str]] = set()  # (caller, class) pairs where the class is instantiated
    callers: dict[str, list[tuple[str, list[JSON]]]] = {}  # with every line it happens on
    partial = fields or {}
    callees: dict[str, list[tuple[str, JSON]]] = {}
    parent: dict[str, tuple[str, JSON]] = {}
    for r in rels:
        if r["status"] != "resolved":
            continue
        ev = r["evidence"][0]
        sites = r["evidence"]
        own_module = (
            r["type"] == "references"
            and r["from"] == "module:" + ev["file"]
            and str(r.get("to", "")).startswith(f"sym:{ev['file']}#")
        )
        if own_module:  # `module.exports = { f }` exposes f; it doesn't use it
            sites = [e for e in sites if _on_route_line(graph, e)]
            if not sites:
                continue
        if r["type"] in (
            "calls",
            "references",
            "reads",
        ):  # a handler registered by reference is used
            callers.setdefault(r["to"], []).append((r["from"], sites))
            if r["type"] == "calls":
                built.add((r["from"], r["to"]))
                callees.setdefault(r["from"], []).append((r["to"], ev))
        elif r["type"] == "contains":
            parent[r["to"]] = (r["from"], ev)
    changed = [s for s in symbol_ids if s in syms]
    idx = GraphIndex(graph)
    # A call or reference on a route's registration line makes that route a dependent:
    # `router.get('/user', auth.user)` registers auth.user without calling it.
    # Only the registration itself, up to where its handler starts when the handler is written
    # inside it (decorated or inline): calls in the handler's body aren't registrations.
    route_spans: dict[str, list[tuple[int, int, str, str, str]]] = {}
    for n in graph.nodes:
        if n.type == "route":
            for rev in n.evidence:
                end = rev.end_line
                handler = idx.nodes.get(str(n.attrs.get("handlerRef")))
                for h in handler.evidence if handler else []:
                    if h.file == rev.file and rev.start_line <= h.start_line <= end:
                        end = h.start_line
                route_spans.setdefault(rev.file, []).append(
                    (rev.start_line, end, n.id, n.label, f"{rev.file}:{rev.start_line}")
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
    at_limit: list[str] = []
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
            at_limit.append(sid)
            continue
        for caller, sites in ups:
            hop_conf = conf if conf == "low" else ("high" if d == 0 else "medium")
            new_path = [_ref(sites[0]), *path]
            why = reason
            names = partial.get(sid) if (caller, sid) not in built else None
            if names and not (mentions is not None and mentions(caller, names)):
                hop_conf, why = "low", _fields_reason(label(sid), names)
            if _is_object(syms.get(caller)):
                # The object is built from something that changed. Which of its readers notice
                # isn't known, so from here on it's possible impact.
                hop_conf = "low"
                why = why or f"shared-object: {label(caller)} is built from {label(sid)}"
            registers = 0
            for ev in sites:
                on_route = False
                for start, end, rid, rlabel, at in route_spans.get(ev["file"], []):
                    if not start <= ev["startLine"] <= end:
                        continue
                    on_route = True
                    here = [_ref(ev), *path]
                    route_path = here if here[0] == at else [at, *here]
                    if _better(bridged.get(rid), hop_conf, route_path):
                        bridged[rid] = Item(rid, rlabel, "route", hop_conf, route_path, why)
                registers += on_route
            if caller in changed or registers == len(sites):
                continue  # code that only registers it doesn't depend on it; the route does
            if _better(found.get(caller), hop_conf, new_path):
                kind = "module" if caller.startswith("module:") else "symbol"
                kind = "binding" if _is_object(syms.get(caller)) else kind
                found[caller] = Item(caller, label(caller), kind, hop_conf, new_path, why)
            queue.append((caller, d + 1, new_path, hop_conf, why))

    # Cut short: somebody past the limit depends on this, and nothing else reached them.
    reached = {*found, *changed}
    out.cut = [s for s in at_limit if any(c not in reached for c, _ in callers.get(s, []))]

    # Start-up: module-level code of the app that runs the change when it's imported.
    boot = _app_modules(graph)
    out.startup = [
        i
        for i in found.values()
        if i.kind == "module" and i.id in boot and not _ref_on_route(graph, i.path[0])
    ]

    # Affected, map layer: from every affected or changed function/model node up to routes.
    starts: list[tuple[str, list[str], str, str | None, int]] = []
    for sid in changed:
        if syms[sid].get("nodeId"):
            starts.append((syms[sid]["nodeId"], [], "high", None, 0))
    for item in found.values():
        node = syms.get(item.id, {}).get("nodeId")
        if node:
            starts.append((node, item.path, item.confidence, item.reason, len(item.path)))
    starts += [
        (n, [], "high", None, 0) for n in node_ids or [] if n in idx.nodes and n not in partial
    ]
    routes: dict[str, Item] = {}
    past: list[tuple[str, str]] = []  # (node, its dependent beyond the limit)
    for node, path, conf, reason, hops in starts:
        _walk_to_routes(idx, node, path, conf, reason, hops, depth, routes, past)
    for node in [n for n in node_ids or [] if n in partial and n in idx.nodes]:
        _walk_fields(idx, node, partial[node], mentions, depth, routes, past)
    for rid, item in bridged.items():  # the map layer's path, when it found one, is richer
        routes.setdefault(rid, item)
    for node, dependent in past:
        sid, up = (f"sym:{i.partition(':')[2]}" for i in (node, dependent))
        if dependent not in routes and up not in reached and sid not in out.cut:
            out.cut.append(sid)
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


CONSTRUCTORS = ("__init__", "constructor", "__new__")


def _is_object(sym: JSON | None) -> bool:
    return (
        sym is not None
        and sym["kind"] == "binding"
        and sym["status"] == "resolved"
        and "nodeId" not in sym
    )


def _app_modules(graph: Graph) -> set[str]:
    """Modules that run when the app starts: those that register routes, whatever imports them,
    and everything any of these imports."""
    out: dict[str, list[str]] = {}
    into: dict[str, list[str]] = {}
    for e in graph.edges:
        if e.type == "imports" and e.src.startswith("module:") and e.dst.startswith("module:"):
            out.setdefault(e.src, []).append(e.dst)
            into.setdefault(e.dst, []).append(e.src)

    def close(start: set[str], nxt: dict[str, list[str]]) -> set[str]:
        seen, queue = set(start), deque(start)
        while queue:
            for n in nxt.get(queue.popleft(), []):
                if n not in seen:
                    seen.add(n)
                    queue.append(n)
        return seen

    routes = {f"module:{ev.file}" for n in graph.nodes if n.type == "route" for ev in n.evidence}
    return close(close(routes, into), out)


def _ref_on_route(graph: Graph, ref: str) -> bool:
    file, _, at = ref.rpartition(":")
    return _on_route_line(graph, {"file": file, "startLine": int(at)})


def _fields_reason(model: str, names: set[str]) -> str:
    return f"model-fields: uses {model}, but doesn't name {', '.join(sorted(names)[:3])}"


def _walk_fields(
    idx: GraphIndex,
    model: str,
    names: set[str],
    mentions: Callable[[str, set[str]], bool] | None,
    depth: int,
    routes: dict[str, Item],
    past: list[tuple[str, str]],
) -> None:
    """Only these fields of the model changed. Code that writes rows or names a field depends on
    that. Code that only uses the model might: possible, low, with the reason."""
    why = _fields_reason(idx.nodes[model].label, names)
    for e in idx.incoming.get(model, []) + idx.outgoing.get(model, []):
        if e.type not in ("reads", "writes"):
            continue
        user, dependency = dependent_and_dependency(e)
        if dependency != model or user not in idx.nodes:
            continue
        sure = e.type == "writes" or (mentions is not None and mentions(user, names))
        conf, reason = ("high", None) if sure else ("low", why)
        _walk_to_routes(
            idx, user, [_edge_ref(e)], conf, reason, 1, depth, routes, past, names, mentions
        )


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
    past: list[tuple[str, str]],
    names: set[str] | None = None,
    mentions: Callable[[str, set[str]], bool] | None = None,
) -> None:
    queue = deque([(start, path, hops, conf, reason)])
    seen = {start}
    while queue:
        node, p, h, conf, reason = queue.popleft()
        if reason and names and mentions is not None and mentions(node, names):
            conf, reason = "medium", None  # a caller of the query names the field
        for e in idx.incoming.get(node, []) + idx.outgoing.get(node, []):
            if e.type not in ROUTE_EDGES:
                continue
            dependent, dependency = dependent_and_dependency(e)
            if dependency != node or dependent in seen or dependent not in idx.nodes:
                continue
            if h >= depth + 1:
                past.append((node, dependent))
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
            queue.append((dependent, new_path, h + (0 if e.type == "handles" else 1), conf, reason))
