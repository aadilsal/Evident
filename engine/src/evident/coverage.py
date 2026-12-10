"""Analysis coverage: what the engine resolved out of what it found, with the reason for each miss.

Not accuracy. Recall needs hand labels (the benchmark); coverage counts the engine's own
decisions, so it can be computed on any repo (ADR-0011). Every unresolved item keeps its file
and line, so "why was this unresolved?" always has an answer.
"""

from __future__ import annotations

import posixpath
from collections.abc import Iterable
from dataclasses import dataclass, field

from evident.extract import PARSED_SUFFIXES
from evident.link import Project
from evident.models import JSON, Node

MAX_ITEMS = 200  # per category; counts stay exact when the list is cut

# Source files Evident finds but doesn't parse (yet). Their presence is a known blind spot.
OTHER_SOURCE = (
    ".go",
    ".java",
    ".kt",
    ".kts",
    ".scala",
    ".rb",
    ".php",
    ".cs",
    ".rs",
    ".swift",
    ".vue",
    ".svelte",
    ".astro",
    ".ex",
    ".exs",
    ".dart",
)
SOURCE_SUFFIXES = PARSED_SUFFIXES  # .ts/.js/.py/.prisma and friends
# Imports of these are assets, not code dependencies.
ASSET_EXTS = frozenset(
    {
        ".css",
        ".scss",
        ".sass",
        ".less",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".avif",
        ".ico",
        ".json",
        ".md",
        ".mdx",
        ".txt",
        ".html",
        ".yaml",
        ".yml",
        ".graphql",
        ".gql",
        ".wasm",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".mp3",
        ".mp4",
        ".webm",
        ".wav",
        ".glsl",
        ".csv",
    }
)
SITE_SLACK = 0  # lines a site may sit above its route's evidence (decorators); set by measurement
ALIAS_PREFIXES = ("@/", "~/", "#", "$lib", "$app")


def is_other_source(path: str) -> bool:
    return path.lower().endswith(OTHER_SOURCE)


@dataclass
class Inventory:
    """Files analyse() found but didn't hand to the extractor, with why."""

    # path -> unsupported-language | too-large
    skipped: dict[str, str] = field(default_factory=dict)
    entry_points: list[JSON] = field(default_factory=list)  # evident.entrypoints


@dataclass
class _Category:
    discovered: int = 0
    resolved: int = 0
    unresolved: list[JSON] = field(default_factory=list)
    gaps: list[JSON] = field(default_factory=list)

    def hit(self) -> None:
        self.discovered += 1
        self.resolved += 1

    def miss(self, reason: str, file: str, line: int | None = None, **extra: str) -> None:
        self.discovered += 1
        item: JSON = {"reason": reason, "file": file}
        if line is not None:
            item["line"] = line
        item.update(extra)
        self.unresolved.append(item)

    def to_dict(self) -> JSON:
        items = sorted(
            self.unresolved,
            key=lambda i: (i["file"], i.get("line", 0), i["reason"], i.get("subject", "")),
        )
        by_reason: dict[str, int] = {}
        for i in items:
            by_reason[i["reason"]] = by_reason.get(i["reason"], 0) + 1
        out: JSON = {
            "discovered": self.discovered,
            "resolved": self.resolved,
            "byReason": dict(sorted(by_reason.items())),
            "unresolved": items[:MAX_ITEMS],
        }
        if len(items) > MAX_ITEMS:
            out["truncated"] = True
        if self.gaps:
            out["gaps"] = sorted(self.gaps, key=lambda g: (g["reason"], g["subject"]))
        return out


def _files(raw_by_path: dict[str, JSON], inventory: Inventory) -> _Category:
    cat = _Category()
    for path, raw in sorted(raw_by_path.items()):
        if not path.endswith(SOURCE_SUFFIXES) or path.endswith(".d.ts"):
            continue
        if not raw or "error" in raw:
            cat.miss("parse-error", path, subject=str(raw.get("error", "no syntax tree"))[:200])
        else:
            cat.hit()
    for path, reason in sorted(inventory.skipped.items()):
        cat.miss(reason, path)
    return cat


def _skipped_target(base: str, inventory: Inventory) -> bool:
    return any(p == base or p.startswith(base + ".") for p in inventory.skipped)


def _dependencies(project: Project, inventory: Inventory) -> _Category:
    """First-party imports only: relative, absolute, alias and workspace specifiers.
    Packages from a registry aren't first-party and aren't counted."""
    cat = _Category()
    for file, s in sorted(project.js.items()):
        is_py = file.endswith(".py")
        for entry in [*s.get("imports", []), *s.get("reexports", [])]:
            spec: str = entry["spec"]
            at: int = entry["line"]
            res = project.resolve_spec(file, spec)
            if res is not None and res[0] == "file":
                cat.hit()
                continue
            if is_py:
                if spec.startswith("."):
                    cat.miss("not-found", file, at, subject=spec)
                continue  # an absolute module we can't find is a package
            if spec.startswith("/"):
                cat.miss("absolute-path", file, at, subject=spec)
            elif spec.startswith("."):
                ext = posixpath.splitext(spec)[1].lower()
                if ext in ASSET_EXTS:
                    continue
                base = posixpath.normpath(posixpath.join(posixpath.dirname(file), spec))
                if is_other_source(spec):
                    cat.miss("unsupported-language", file, at, subject=spec)
                elif _skipped_target(base, inventory):
                    cat.miss("target-not-analysed", file, at, subject=spec)
                else:
                    cat.miss("not-found", file, at, subject=spec)
            elif spec.startswith(ALIAS_PREFIXES):
                cat.miss("unresolved-alias", file, at, subject=spec)
            elif any(spec == w or spec.startswith(w + "/") for w in project.workspaces):
                cat.miss("unresolved-workspace", file, at, subject=spec)
        for at in s.get("dynImports", []):
            cat.miss("dynamic-import", file, at)
    return cat


PY_ROUTE_DECOS = frozenset(
    {
        "get",
        "post",
        "put",
        "patch",
        "delete",
        "head",
        "options",
        "trace",
        "route",
        "api_route",
        "websocket",
    }
)
PY_ROUTE_CALLS = frozenset(
    {"add_url_rule", "add_api_route", "add_route", "add_api_websocket_route"}
)
DJANGO_PATHS = frozenset({"path", "re_path", "url"})
# Server frameworks whose objects register routes; an HTTP *client* (axios, fetch wrappers)
# makes calls of the same shape and must not count.
SERVER_PACKAGES = frozenset(
    {
        "express",
        "fastify",
        "koa",
        "koa-router",
        "@koa/router",
        "hono",
        "restify",
        "@hapi/hapi",
        "polka",
        "elysia",
        "h3",
        "router",
        "express-promise-router",
    }
)
VIEW_SUFFIXES = ("ViewSet", "Viewset", "View", "APIView")
# Out of scope per docs/labelling-guide.md: routes in these folders aren't the app's.
SITE_SKIP_DIRS = frozenset({"test", "tests", "__tests__", "e2e", "spec", "example", "examples"})


def _route_path(path: str | None) -> bool:
    """A URL path, not some other string (`@mock.patch('requests.get')` isn't a route)."""
    return path is not None and (path == "" or path.startswith(("/", "<")))


def _looks_like_view(arg: JSON | None, kw: JSON | None) -> bool:
    if "basename" in (kw or {}):
        return True
    chain = (arg or {}).get("chain") or [(arg or {}).get("name", "")]
    return bool(chain) and str(chain[-1]).endswith(VIEW_SUFFIXES)


def _server_receiver(project: Project, file: str, name: str) -> bool:
    return any(p.package in SERVER_PACKAGES for p in project.taint(file, name))


def _str_arg(args: list[JSON] | None, kw: JSON | None, *names: str) -> str | None:
    first = args[0] if args else None
    if isinstance(first, dict) and first.get("k") == "str":
        return str(first.get("value", ""))
    for name in names:
        v = (kw or {}).get(name)
        if isinstance(v, dict) and v.get("k") == "str":
            return str(v.get("value", ""))
    return None


def _is_mount(arg: JSON | None) -> bool:
    """`include(...)`, `x.urls`, `admin.site.urls`: a mount of other patterns, not a route."""
    if not isinstance(arg, dict):
        return False
    chain = arg.get("chain") or []
    return (arg.get("k") == "call" and chain[-1:] == ["include"]) or chain[-1:] == ["urls"]


def route_sites(project: Project) -> list[tuple[str, int, str]]:
    """Route-shaped registrations, found syntactically and independent of any adapter:
    route decorators, `app.get('/x', h)`-style calls, Flask/FastAPI `add_*` calls, DRF
    `router.register('x', ViewSet)` and Django `path('x', view)`. Each one should be matched by
    a route node; an unmatched one is a structure the adapters never detected (class H)."""
    sites: list[tuple[str, int, str]] = []
    for file, s in project.js.items():
        if SITE_SKIP_DIRS & set(file.split("/")[:-1]):
            continue
        is_py = file.endswith(".py")
        holders = [*s.get("scopes", {}).values(), *s.get("classes", {}).values()]
        for info in holders:
            for d in info.get("decorators", []) if is_py else []:
                chain = d.get("chain") or []
                path = _str_arg(d.get("args"), d.get("kw"), "path", "rule")
                if len(chain) >= 2 and chain[-1] in PY_ROUTE_DECOS and _route_path(path):
                    sites.append((file, d["line"], f"@{'.'.join(chain)}({path!r})"))
            for c in info.get("calls", []):
                chain = c["c"]
                if not is_py:
                    path = c.get("p")
                    if (
                        path is not None
                        and path.startswith(("/", "*"))
                        and c.get("n", 0) >= 2
                        and _server_receiver(project, file, chain[0])
                    ):
                        sites.append((file, c["l"], f"{'.'.join(chain)}({path!r})"))
                    continue
                args = c.get("a") or []
                path = _str_arg(args, c.get("kw"), "path", "rule", "prefix")
                if path is None:
                    continue
                name = chain[-1]
                if (
                    (len(chain) >= 2 and name in PY_ROUTE_CALLS)
                    or (
                        len(chain) == 2
                        and name == "register"
                        and len(args) >= 2
                        and _looks_like_view(args[1], c.get("kw"))
                    )
                    or (
                        len(chain) == 1
                        and name in DJANGO_PATHS
                        and len(args) >= 2
                        and not _is_mount(args[1])
                    )
                ):
                    sites.append((file, c["l"], f"{'.'.join(chain)}({path!r})"))
    return sorted(set(sites))


def _routes(nodes: Iterable[Node], stack: JSON | None, project: Project | None = None) -> _Category:
    cat = _Category()
    covered: dict[str, list[tuple[int, int]]] = {}
    for n in nodes:
        if n.type != "route":
            continue
        for ev in n.evidence:
            covered.setdefault(ev.file, []).append((ev.start_line, ev.end_line))
        ev = n.evidence[0]
        if n.attrs.get("dynamic"):
            cat.miss("dynamic-path", ev.file, ev.start_line, subject=n.label, nodeId=n.id)
        elif n.source == "inferred":
            cat.miss("unconfirmed-path", ev.file, ev.start_line, subject=n.label, nodeId=n.id)
        else:
            cat.hit()
    # Route-shaped code no route points back to: found, but never understood.
    for file, at, subject in route_sites(project) if project is not None else []:
        spans = covered.get(file, [])
        if not any(start - SITE_SLACK <= at <= end for start, end in spans):
            cat.miss("unrecognised-registration", file, at, subject=subject[:300])
    from evident.adapters import ADAPTERS  # here: adapters import the linker this module uses

    stack = stack or {}
    for name in stack.get("unsupported", []):
        cat.gaps.append({"reason": "unsupported-framework", "subject": name})
    if cat.discovered == 0:
        frameworks = {a.label for a in ADAPTERS if a.kind == "framework"}
        for name in sorted(frameworks & set(stack.get("detected", []))):
            cat.gaps.append({"reason": "no-routes-recognised", "subject": name})
    return cat


def compute(
    project: Project,
    nodes: Iterable[Node],
    stack: JSON | None,
    inventory: Inventory | None = None,
) -> JSON:
    inv = inventory or Inventory()
    return {
        "files": _files(project.raw, inv).to_dict(),
        "dependencies": _dependencies(project, inv).to_dict(),
        "routes": _routes(nodes, stack, project).to_dict(),
    }


def ratio(category: JSON) -> str:
    """`46/50 (92%)`, rounded down so 100% means nothing is unresolved; `0/0` if none found."""
    d, r = category["discovered"], category["resolved"]
    return f"{r}/{d} ({100 * r // d}%)" if d else "0/0"


def summary(coverage: JSON) -> JSON:
    """Counts only, for the CLI's stats: no item lists."""
    out: JSON = {}
    for name, cat in coverage.items():
        entry: JSON = {k: cat[k] for k in ("discovered", "resolved", "byReason")}
        if cat.get("gaps"):
            entry["gaps"] = [f"{g['reason']}: {g['subject']}" for g in cat["gaps"]]
        out[name] = entry
    return out


LABELS = {
    "files": "files",
    "dependencies": "imports",
    "routes": "routes",
    "symbols": "symbols",
    "calls": "calls",
}


def lines(coverage: JSON) -> str:
    """Human summary: one ratio per category, then the top reasons for what's unresolved."""
    ratios = " · ".join(f"{LABELS.get(k, k)} {ratio(v)}" for k, v in coverage.items())
    out = [f"  analysis coverage: {ratios}"]
    for name, cat in coverage.items():
        reasons = sorted(cat["byReason"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        parts = [f"{n} {r}" for r, n in reasons]
        parts += [f"{g['reason']}: {g['subject']}" for g in cat.get("gaps", [])]
        if parts:
            out.append(f"    unresolved {LABELS.get(name, name)}: " + ", ".join(parts))
    return "\n".join(out)
