"""Fastify adapter: `Fastify()` instances, `register(plugin, { prefix })` encapsulation,
`METHOD(path, [opts], handler)`, `route({ method, url, handler })`, and auth hooks
(`addHook('onRequest', â€¦)`, route `preHandler`/`onRequest`).

Reuses the Express extractor's captured member calls. Counting rules:
docs/labelling-guide.md (Fastify).
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from typing import Any

from evident.adapters._js import js_text
from evident.adapters._text import NONE, UNKNOWN, Text
from evident.adapters.express import METHODS, Route, add, emit_route, fn_target
from evident.link import FnKey, LinkContext, Pkg, Project, Sym
from evident.universal.js import MODULE

JSON = dict[str, Any]
FRAMEWORK = "fastify"
HOOKS = frozenset({"onRequest", "preParsing", "preValidation", "preHandler"})
GUARD_OPTS = ("onRequest", "preValidation", "preHandler")
IKey = tuple[str, str, str]  # (file, scope, binding)


@dataclass
class _Instance:
    root: bool
    routes: list[Route] = field(default_factory=list)
    hooks: list[tuple[str, JSON, int]] = field(default_factory=list)
    children: list[tuple[Text, IKey]] = field(default_factory=list)


def _is_fastify(project: Project, file: str, callee: list[str] | None) -> bool:
    if not callee or len(callee) != 1:
        return False
    target = project.resolve(file, callee[0])
    return isinstance(target, Pkg) and target.package == "fastify"


def _flat(desc: JSON | None) -> list[JSON]:
    if desc is None:
        return []
    return [i for d in desc["items"] for i in _flat(d)] if desc["k"] == "array" else [desc]


def _plugin_key(project: Project, file: str, desc: JSON) -> IKey | None:
    key: FnKey | None = None
    if desc["k"] == "require":
        res = project.resolve_spec(file, desc["spec"])
        if res is not None and res[0] == "file":
            key = project.scope_of(project.resolve_export(res[1], "default"))
    else:
        key = fn_target(project, file, desc)
    if key is None:
        return None
    params = project.js[key[0]]["scopes"][key[1]].get("params", [])
    return (key[0], key[1], params[0]) if params and params[0] else None


AUTOLOAD = frozenset({"@fastify/autoload", "fastify-autoload"})


def _is_package(project: Project, file: str, name: str, packages: frozenset[str]) -> bool:
    target = project.resolve(file, name)
    return isinstance(target, Pkg) and target.package in packages


def _autoload_dir(file: str, desc: JSON | None) -> str | None:
    """`path.join(__dirname, 'routes')`, `join(import.meta.dirname, 'routes')`, `${dir}/routes`."""
    if desc is None:
        return None
    parts = desc.get("args") if desc["k"] == "call" else desc.get("parts")
    if not parts or (desc["k"] == "call" and (desc.get("chain") or [""])[-1] != "join"):
        return None
    names = [p["value"] for p in parts if p["k"] == "str"]
    # Everything that isn't literal must be the one leading "this file's directory" expression.
    head = parts[0]
    here = head["k"] == "other" or (head["k"] == "id" and head["name"].lower().endswith("dirname"))
    if len(names) != len(parts) - 1 or not here:
        return None
    joined = posixpath.normpath(
        posixpath.join(posixpath.dirname(file), *(n.strip("/") for n in names))
    )
    return None if joined.startswith("..") else joined


def _autoloaded(project: Project, file: str, opts: JSON) -> list[tuple[Text, IKey]]:
    """Plugins @fastify/autoload finds under `dir`: each gets its folder path as its prefix."""
    props = opts.get("props", {})
    root = _autoload_dir(file, props.get("dir"))
    if root is None:
        return []
    extra = (props.get("options") or {}).get("props", {}).get("prefix")
    base = (js_text(project, file, MODULE, extra) or UNKNOWN) if extra else NONE
    by_folder = props.get("dirNameRoutePrefix", {}).get("value") is not False
    params = props.get("routeParams", {}).get("value") is True
    out = []
    for f in sorted(project.js):
        if not f.startswith(root + "/") or posixpath.basename(f).startswith("autohooks."):
            continue
        fn = project.scope_of(project.resolve_export(f, "default"))
        names = project.js[fn[0]]["scopes"][fn[1]].get("params") if fn else None
        if fn is None or not names or not names[0]:
            continue
        key: IKey = (fn[0], fn[1], names[0])
        folder = posixpath.dirname(f)[len(root) :] if by_folder else ""
        if params:
            folder = "/".join(
                f":{s.lstrip('_')}" if s.startswith("_") else s for s in folder.split("/")
            )
        own = project.js[f]["vars"].get("autoPrefix")
        if own is not None:
            folder_text = js_text(project, f, MODULE, own.get("value")) or UNKNOWN
        else:
            folder_text = (folder, 1.0)
        # fastify-plugin breaks encapsulation, so its routes don't take the prefix.
        callee = project.js[f]["vars"].get("default", {}).get("callee") or []
        if callee and _is_package(project, f, callee[0], frozenset({"fastify-plugin"})):
            folder_text = NONE
        out.append((add(base, folder_text), key))
    return out


def link(ctx: LinkContext) -> None:
    project = ctx.project
    instances: dict[IKey, _Instance] = {}
    for file, s in project.js.items():
        for name, var in s["vars"].items():
            if _is_fastify(project, file, var.get("callee")):
                instances[(file, MODULE, name)] = _Instance(root=True)
        for scope, info in s["scopes"].items():
            for name, local in info.get("locals", {}).items():
                if _is_fastify(project, file, local.get("callee")):
                    instances[(file, scope, name)] = _Instance(root=True)
    if not instances:
        return

    def lookup(file: str, scope: str, name: str) -> IKey | None:
        scopes = project.js[file]["scopes"]
        cur: str | None = scope
        while cur is not None and cur != MODULE:
            if (file, cur, name) in instances:
                return (file, cur, name)
            params = scopes.get(cur, {}).get("params", [])
            if params and params[0] == name:  # plugin body: `async (fastify, opts) => {…}`
                instances.setdefault((file, cur, name), _Instance(root=False))
                return (file, cur, name)
            cur = scopes.get(cur, {}).get("parent")
        local = project.local_binding(file, scope, name) or project.js[file]["vars"].get(name)
        made_from = (local or {}).get("callee") or []
        if made_from[1:] == ["withTypeProvider"] and made_from[0] != name:
            return lookup(file, scope, made_from[0])  # const app = fastify.withTypeProvider()
        target = project.resolve(file, name)
        if isinstance(target, Sym) and (target.file, MODULE, target.name) in instances:
            return (target.file, MODULE, target.name)
        return None

    for file, raw in sorted(project.raw.items()):
        for c in raw.get("express", {}).get("calls", []):
            if len(c["recv"]) != 1:
                continue
            key = lookup(file, c.get("s", MODULE), c["recv"][0])
            if key is None:
                continue
            inst = instances[key]
            args, m = c["args"], c["m"]
            scope = c.get("s", MODULE)
            if m in METHODS and len(args) >= 2:
                opts = args[1] if len(args) > 2 and args[1]["k"] == "obj" else None
                mws = [
                    (file, d, c["l"])
                    for o in GUARD_OPTS
                    for d in _flat((opts or {}).get("props", {}).get(o))
                ]
                inst.routes.append(Route(file, m, args[0], args[-1], mws, c["l"], c["e"], scope))
            elif m == "route" and args and args[0]["k"] == "obj":
                props = args[0]["props"]
                url, handler = props.get("url") or props.get("path"), props.get("handler")
                if url is None or handler is None:
                    continue
                mws = [(file, d, c["l"]) for o in GUARD_OPTS for d in _flat(props.get(o))]
                for verb in _flat(props.get("method")):
                    if verb["k"] == "str" and verb["value"].lower() in METHODS:
                        at, name = (c["l"], c["e"]), verb["value"].lower()
                        inst.routes.append(Route(file, name, url, handler, mws, *at, scope))
            elif m == "register" and args:
                opts = args[1] if len(args) > 1 and args[1]["k"] == "obj" else {}
                if args[0]["k"] == "id" and _is_package(project, file, args[0]["name"], AUTOLOAD):
                    for autoloaded in _autoloaded(project, file, opts):
                        instances.setdefault(autoloaded[1], _Instance(root=False))
                        inst.children.append(autoloaded)
                    continue
                child = _plugin_key(project, file, args[0])
                if child is None:
                    continue
                instances.setdefault(child, _Instance(root=False))
                p = opts.get("props", {}).get("prefix")
                prefix = (js_text(project, file, scope, p) or UNKNOWN) if p is not None else NONE
                inst.children.append((prefix, child))
            elif m == "addHook" and len(args) >= 2 and args[0].get("value") in HOOKS:
                inst.hooks.extend((file, d, c["l"]) for d in _flat(args[1]))

    reached: set[IKey] = set()

    def walk(
        key: IKey,
        base: Text,
        inherited: list[tuple[str, JSON, int]],
        seen: frozenset[IKey],
        inferred: bool,
    ) -> None:
        reached.add(key)
        inst = instances[key]
        hooks = [*inherited, *inst.hooks]
        for route in sorted(inst.routes, key=lambda r: r.line):
            local = js_text(project, route.file, route.scope, route.path)
            emit_route(ctx, route, base, local, [*hooks, *route.mws], inferred, FRAMEWORK)
        for prefix, child in inst.children:
            if child not in seen:
                walk(child, add(base, prefix), hooks, seen | {child}, inferred)

    for key, inst in sorted(instances.items()):
        if inst.root:
            walk(key, NONE, [], frozenset({key}), False)
    for key, inst in sorted(instances.items()):
        if key not in reached and inst.routes:
            walk(key, NONE, [], frozenset({key}), True)
    if any(i.routes for i in instances.values()):
        ctx.adapters.append("fastify")
