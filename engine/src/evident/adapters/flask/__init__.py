"""Flask adapter: `Flask()`/`Blueprint()` instances, `@x.route` and `@x.get` views,
`add_url_rule`, `register_blueprint(url_prefix=...)`, decorator and `before_request` guards.
Counting rules: docs/labelling-guide.md (Flask).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from evident.adapters._py import (
    Key,
    add,
    alias_params,
    deco_desc,
    emit_route,
    expand,
    flask_path,
    fn_of,
    from_package,
    prefix_of,
    str_list,
)
from evident.adapters._text import UNKNOWN, Text
from evident.link import FnKey, LinkContext, Ns, Project, Sym
from evident.universal.js import MODULE

JSON = dict[str, Any]
FRAMEWORK = "flask"
VERBS = frozenset({"get", "post", "put", "patch", "delete"})
Guard = tuple[str, JSON | str, int]


@dataclass
class _Inst:
    kind: str  # app | blueprint
    prefix: Text = ("", 1.0)
    routes: list[tuple[list[str], Text, FnKey | None, str, int, int, list[Guard]]] = field(
        default_factory=list
    )
    hooks: list[Guard] = field(default_factory=list)
    children: list[tuple[Text, Key]] = field(default_factory=list)


def _path(project: Project, file: str, scope: str, desc: JSON | None) -> Text:
    """A rule or url_prefix argument with `<params>` normalised."""
    value, conf = prefix_of(project, file, scope, desc)
    return (flask_path(value), conf)


def _rule(project: Project, file: str, desc: JSON) -> Text:
    path = _path(project, file, MODULE, desc)
    return ("/*", 0.0) if path == UNKNOWN else path


def _ctor(project: Project, file: str, callee: list[str] | None, depth: int = 0) -> str | None:
    """`Flask`/`Blueprint`, also through a subclass: `class BaseFlask(Flask)`, `BaseFlask(...)`."""
    if not callee or depth > 3:
        return None
    if from_package(project, file, callee, "flask") is not None:
        return callee[-1]
    if len(callee) != 1:
        return None
    target = project.resolve(file, callee[0])
    if not isinstance(target, Sym) or target.file not in project.js:
        return None
    cls = project.js[target.file]["classes"].get(target.name) or {}
    for base in cls.get("bases", []):
        found = _ctor(project, target.file, base.split("."), depth + 1)
        if found in ("Flask", "Blueprint"):
            return found
    return None


def link(ctx: LinkContext) -> None:
    project = ctx.project
    insts: dict[Key, _Inst] = {}
    for file, s in project.js.items():
        if not file.endswith(".py"):
            continue
        bindings = [(MODULE, n, v) for n, v in s["vars"].items()]
        bindings += [
            (scope, n, loc)
            for scope, sc in s["scopes"].items()
            for n, loc in sc.get("locals", {}).items()
        ]
        for scope, name, v in bindings:
            ctor = _ctor(project, file, v.get("callee"))
            if ctor == "Flask":
                insts[(file, name)] = _Inst("app")
            elif ctor == "Blueprint":
                insts[(file, name)] = _Inst(
                    "blueprint", _path(project, file, scope, v.get("kw", {}).get("url_prefix"))
                )
    if not insts:
        return

    aliases: dict[Key, Key] = {}  # (file, parameter) -> the instance passed in

    def inst_of(file: str, desc: JSON) -> Key | None:
        target: object = None
        if desc.get("k") == "id":
            target = project.resolve(file, desc["name"])
        elif desc.get("k") == "member" and len(desc["chain"]) == 2:
            ns = project.resolve(file, desc["chain"][0])
            if isinstance(ns, Ns):
                target = project.resolve_export(ns.file, desc["chain"][1])
        if isinstance(target, Sym) and (target.file, target.name) in insts:
            return (target.file, target.name)
        if desc.get("k") == "id" and (file, desc["name"]) in insts:
            return (file, desc["name"])
        return aliases.get((file, desc["name"])) if desc.get("k") == "id" else None

    alias_params(project, inst_of, aliases)

    for file, s in project.js.items():
        if not file.endswith(".py"):
            continue
        for scope, info in s["scopes"].items():
            decos = info.get("decorators", [])
            others: list[Guard] = []
            routes: list[tuple[Key, list[str], Text, int]] = []
            for deco in decos:
                chain = deco.get("chain") or []
                key = inst_of(file, {"k": "id", "name": chain[0]}) if len(chain) == 2 else None
                if key is not None and chain[1] in ("route", *VERBS):
                    args, kw = deco.get("args", []), deco.get("kw", {})
                    rule = args[0] if args else kw.get("rule")
                    if not rule:
                        continue
                    methods = str_list(kw.get("methods")) if chain[1] == "route" else [chain[1]]
                    path = _rule(project, file, rule)
                    routes.append((key, methods or ["GET"], path, deco["line"]))
                elif key is not None and chain[1] in ("before_request", "before_app_request"):
                    insts[key].hooks.append((file, {"k": "id", "name": scope}, deco["line"]))
                else:
                    others.append((file, deco_desc(deco), deco["line"]))
            for key, methods, path, _at in routes:
                insts[key].routes.append(
                    (methods, path, (file, scope), file, info["line"], info["end"], others)
                )
            for call in info["calls"]:
                c = call["c"]
                if len(c) != 2:
                    continue
                parent = inst_of(file, {"k": "id", "name": c[0]})
                if parent is None:
                    continue
                args, kw = call.get("a", []), call.get("kw", {})
                if c[1] == "register_blueprint" and args:
                    prefix = _path(project, file, scope, kw.get("url_prefix"))
                    for at, arg in expand(project, file, scope, args[0]):
                        child = inst_of(at, arg)
                        if child is not None:
                            insts[parent].children.append((prefix, child))
                elif c[1] == "add_url_rule" and args:
                    view = kw.get("view_func") or (args[2] if len(args) > 2 else None)
                    handler = fn_of(project, file, view) if view else None
                    methods = str_list(kw.get("methods")) or ["GET"]
                    insts[parent].routes.append(
                        (
                            methods,
                            _rule(project, file, args[0]),
                            handler,
                            file,
                            call["l"],
                            call["e"],
                            [],
                        )
                    )
                elif c[1] == "before_request" and args:
                    insts[parent].hooks.append((file, args[0], call["l"]))

    reached: set[Key] = set()

    def walk(
        key: Key, base: Text, inherited: list[Guard], seen: frozenset[Key], inferred: bool
    ) -> None:
        reached.add(key)
        inst = insts[key]
        base = add(base, inst.prefix)
        hooks = [*inherited, *inst.hooks]
        for methods, path, handler, file, start, end, guards in inst.routes:
            full, conf = add(base, path)
            for m in methods:
                emit_route(
                    ctx,
                    file=file,
                    method=m,
                    path=full,
                    framework=FRAMEWORK,
                    start=start,
                    end=end,
                    handler=handler,
                    guards=[*hooks, *guards],
                    inferred=inferred,
                    conf=conf,
                )
        for prefix, child in inst.children:
            if child not in seen:
                walk(child, add(base, prefix), hooks, seen | {child}, inferred)

    for key, inst in sorted(insts.items()):
        if inst.kind == "app":
            walk(key, ("", 1.0), [], frozenset({key}), False)
    for key, inst in sorted(insts.items()):
        if key not in reached and inst.routes:
            walk(key, ("", 1.0), [], frozenset({key}), True)
    if any(i.routes for i in insts.values()):
        ctx.adapters.append("flask")
