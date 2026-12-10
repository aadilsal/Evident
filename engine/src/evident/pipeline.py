"""Link stage: per-file facts -> graph (adapters, then the universal layer)."""

from __future__ import annotations

from evident.adapters import ADAPTERS, detect_stack
from evident.coverage import Inventory, compute
from evident.entrypoints import drop_applications
from evident.extract import FileFacts
from evident.link import LinkContext, Project
from evident.models import Graph, RepoInfo
from evident.symbols import inventory as symbol_inventory
from evident.symbols import mark_public
from evident.symbols import relations as symbol_relations
from evident.universal.build import build


def link(facts: dict[str, FileFacts], repo: RepoInfo, inventory: Inventory | None = None) -> Graph:
    project = Project({path: f.raw for path, f in facts.items()})
    ctx = LinkContext(project, repo.sha)
    for adapter in ADAPTERS:
        adapter.link(ctx)
    build(ctx)
    edges = ctx.finish()
    graph = Graph(repo, sorted(ctx.nodes.values(), key=lambda n: n.id), edges)
    graph.stack = detect_stack(project, ctx.adapters)
    graph.coverage = compute(project, graph.nodes, graph.stack, inventory)
    graph.symbols, graph.coverage["symbols"] = symbol_inventory(project, graph.nodes)
    if inventory is not None and inventory.entry_points:
        routes = {ev.file for n in graph.nodes if n.type == "route" for ev in n.evidence}
        graph.entry_points = drop_applications(inventory.entry_points, routes)
        mark_public(project, graph.symbols, graph.entry_points)
    graph.relations, graph.coverage["calls"] = symbol_relations(project, graph.symbols, repo.sha)
    return graph
