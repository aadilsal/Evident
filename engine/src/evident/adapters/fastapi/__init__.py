"""FastAPI adapter: `FastAPI()`/`APIRouter()` instances, decorator routes, `include_router`
prefixes and `Depends(...)` dependencies as guards. Counting rules: docs/labelling-guide.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from evident.adapters._py import (
    Key,
    add,
    alias_params,
    emit_route,
    expand,
    fastapi_path,
    from_package,
    prefix_of,
    str_list,
)
from evident.adapters._text import UNKNOWN, Text
from evident.link import AUTH_RE, LinkContext, Ns, Project, Sym
from evident.universal.js import MODULE

JSON = dict[str, Any]
FRAMEWORK = "fastapi"
VERBS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})
_ANNOTATED_DEP = re.compile(r"Depends\(\s*(\w+)")


@dataclass
class _Inst:
    kind: str  # app | router
    prefix: Text = ("", 1.0)
    deps: list[tuple[str, JSON, int]] = field(default_factory=list)
    # (file, method, path, scope, start, end, guards)
    routes: list[tuple[str, str, Text, str, int, int, list[tuple[str, JSON, int]]]] = field(
        default_factory=list
    )
    children: list[tuple[Text, Key, list[tuple[str, JSON, int]]]] = field(default_factory=list)


def _path(project: Project, file: str, scope: str, desc: JSON | None) -> Text:
    """A path or prefix argument with `{param}` normalised."""
    value, conf = prefix_of(project, file, scope, desc)
    return (fastapi_path(value), conf)


def _dep_name(desc: JSON) -> str:
    inner = (desc.get("args") or [{}])[0]
    return str(inner.get("name") or ".".join(inner.get("chain") or []))


def _deps(file: str, desc: JSON | None, at: int) -> list[tuple[str, JSON, int]]:
    """Auth-like `Depends(...)` only: `get_db` is plumbing, `get_current_user` is a guard."""
    if not desc or desc.get("k") != "array":
        return []
    return [
        (file, d, at)
        for d in desc["items"]
        if d.get("k") == "call" and AUTH_RE.search(_dep_name(d))
    ]


def link(ctx: LinkContext) -> None:
    project = ctx.project
    insts: dict[Key, _Inst] = {}
    for file, s in project.js.items():
        if not file.endswith(".py"):
            continue
        bindings = [(MODULE, name, v) for name, v in s["vars"].items()]
        bindings += [
            (scope, name, loc)
            for scope, sc in s["scopes"].items()
            for name, loc in sc.get("locals", {}).items()
        ]
        for scope, name, v in bindings:
            pkg = from_package(project, file, v.get("callee"), "fastapi")
            if pkg is None:
                continue
            ctor = (v.get("callee") or [""])[-1]
            if ctor not in ("FastAPI", "APIRouter"):
                continue
            kw = v.get("kw", {})
            insts[(file, name)] = _Inst(
                "app" if ctor == "FastAPI" else "router",
                _path(project, file, scope, kw.get("prefix")),
                _deps(file, kw.get("dependencies"), v.get("line", 1)),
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

    def returned_inst(file: str, desc: JSON) -> Key | None:
        """`include_router(build_api_router())`: the router the builder returns."""
        if desc.get("k") != "call" or len(desc.get("chain") or []) != 1:
            return None
        fn = project.scope_of(project.resolve(file, desc["chain"][0]))
        if fn is None:
            return None
        for ret in project.js[fn[0]]["scopes"].get(fn[1], {}).get("returns", []):
            if (fn[0], ret) in insts:
                return (fn[0], ret)
        return None

    for file, s in project.js.items():
        if not file.endswith(".py"):
            continue
        for scope, info in s["scopes"].items():
            for deco in info.get("decorators", []):
                chain = deco.get("chain") or []
                if len(chain) != 2 or (chain[1] not in VERBS and chain[1] != "api_route"):
                    continue
                key = inst_of(file, {"k": "id", "name": chain[0]})
                if key is None:
                    continue
                args, kw = deco.get("args", []), deco.get("kw", {})
                path_desc = args[0] if args else kw.get("path")
                if not path_desc:
                    continue
                path = _path(project, file, MODULE, path_desc)
                path = ("/*", 0.0) if path == UNKNOWN else path
                methods = str_list(kw.get("methods")) if chain[1] == "api_route" else [chain[1]]
                guards = _deps(file, kw.get("dependencies"), deco["line"])
                deps = [d for d in info.get("defaults", {}).values() if d.get("k") == "call"]
                deps = [d for d in deps if (d.get("chain") or [""])[-1] in ("Depends", "Security")]
                for anno in info.get("annos", {}).values():
                    deps += [
                        {"k": "call", "chain": ["Depends"], "args": [{"k": "id", "name": n}]}
                        for n in _ANNOTATED_DEP.findall(anno)
                    ]
                guards += [(file, d, deco["line"]) for d in deps if AUTH_RE.search(_dep_name(d))]
                for m in methods or ["GET"]:
                    insts[key].routes.append(
                        (file, m, path, scope, info["line"], info["end"], guards)
                    )
            for call in info["calls"]:
                c = call["c"]
                kw = call.get("kw", {})
                router = (call.get("a") or [kw.get("router")])[0]
                if len(c) != 2 or c[1] != "include_router" or not router:
                    continue
                parent = inst_of(file, {"k": "id", "name": c[0]})
                if parent is None:
                    continue
                prefix = _path(project, file, scope, kw.get("prefix"))
                deps = _deps(file, kw.get("dependencies"), call["l"])
                for at, arg in expand(project, file, scope, router):
                    child = inst_of(at, arg) or returned_inst(at, arg)
                    if child is not None:
                        insts[parent].children.append((prefix, child, deps))

    reached: set[Key] = set()

    def walk(
        key: Key,
        base: Text,
        inherited: list[tuple[str, JSON, int]],
        seen: frozenset[Key],
        inferred: bool,
    ) -> None:
        reached.add(key)
        inst = insts[key]
        base = add(base, inst.prefix)
        deps = [*inherited, *inst.deps]
        for file, method, path, scope, start, end, guards in inst.routes:
            full, conf = add(base, path)
            emit_route(
                ctx,
                file=file,
                method=method,
                path=full,
                framework=FRAMEWORK,
                start=start,
                end=end,
                handler=(file, scope),
                guards=[*deps, *guards],
                inferred=inferred,
                conf=conf,
            )
        for prefix, child, child_deps in inst.children:
            if child not in seen:
                walk(child, add(base, prefix), [*deps, *child_deps], seen | {child}, inferred)

    for key, inst in sorted(insts.items()):
        if inst.kind == "app":
            walk(key, ("", 1.0), [], frozenset({key}), False)
    for key, inst in sorted(insts.items()):
        if key not in reached and inst.routes:
            walk(key, ("", 1.0), [], frozenset({key}), True)
    if any(i.routes for i in insts.values()):
        ctx.adapters.append("fastapi")
