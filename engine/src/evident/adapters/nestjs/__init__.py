"""NestJS adapter: `@Controller` classes, HTTP-method decorators, the global prefix, and guards
(`@UseGuards` on class or method, `APP_GUARD` providers, `app.useGlobalGuards`).

Handlers are controller methods; their calls into injected services resolve through
constructor parameter properties in the universal layer. Counting rules:
docs/labelling-guide.md (NestJS).
"""

from __future__ import annotations

import re
from typing import Any

import tree_sitter as ts

from evident.adapters._js import call_args, describe, enclosing_scope, js_text, walk_calls
from evident.adapters._text import MAYBE_CONF, NONE, UNKNOWN, Text
from evident.adapters.express import add
from evident.link import FnKey, LinkContext, Ns, Pkg, Project, Sym
from evident.syntax import chain, line, text, unwrap
from evident.universal.js import MODULE, FnKeys

JSON = dict[str, Any]
FRAMEWORK = "nestjs"
HTTP = {
    "Get": "GET",
    "Post": "POST",
    "Put": "PUT",
    "Patch": "PATCH",
    "Delete": "DELETE",
    "All": "ALL",
    "Head": "HEAD",
    "Options": "OPTIONS",
}
_APP_GUARD = re.compile(r"provide\s*:\s*APP_GUARD\s*,\s*useClass\s*:\s*(\w+)")


def extract(rel_path: str, tree: ts.Tree, fn_keys: FnKeys) -> JSON | None:
    prefixes, guards = [], []
    for call in walk_calls(tree.root_node):
        fn = call.child_by_field_name("function")
        if call.type != "call_expression" or fn is None or fn.type != "member_expression":
            continue
        prop = text(fn.child_by_field_name("property"))
        args = call_args(call)
        if prop == "setGlobalPrefix" and args:
            scope = enclosing_scope(call, fn_keys)
            prefixes.append([describe(args[0], fn_keys), line(call), scope])
        elif prop == "useGlobalGuards":
            for a in args:
                a = unwrap(a)
                if a.type == "new_expression":
                    c = chain(a.child_by_field_name("constructor"))
                    if c and len(c) == 1:
                        guards.append([c[0], line(call)])
    source = text(tree.root_node)
    for m in _APP_GUARD.finditer(source):
        guards.append([m.group(1), source.count("\n", 0, m.start()) + 1])
    out: JSON = {}
    if prefixes:
        out["prefixes"] = prefixes
    if guards:
        out["guards"] = guards
    return out or None


def _path(project: Project, file: str, args: list[JSON]) -> Text:
    """Decorator path argument: 'users', ['a', 'b'] (first wins) or { path: 'users' }."""
    if not args:
        return NONE
    a = args[0]
    if a["k"] == "array":
        a = a["items"][0] if a["items"] else {"k": "str", "value": ""}
    elif a["k"] == "obj":
        a = a["props"].get("path", {"k": "str", "value": ""})
    return js_text(project, file, MODULE, a) or UNKNOWN


def _named_classes(project: Project, file: str, desc: JSON) -> list[Sym]:
    """Classes in `controllers: [A, B]` or `controllers: Object.values(controllers)`."""
    if desc["k"] == "array":
        return [c for d in desc["items"] for c in _named_classes(project, file, d)]
    if desc["k"] == "call" and desc.get("chain") == ["Object", "values"] and desc["args"]:
        ns = project.resolve(file, desc["args"][0].get("name", ""))
        return _exported_classes(project, ns.file) if isinstance(ns, Ns) else []
    target = project.resolve(file, desc["name"]) if desc["k"] == "id" else None
    return [target] if isinstance(target, Sym) else []


def _exported_classes(project: Project, file: str, depth: int = 0) -> list[Sym]:
    """Every class a barrel file exports, through `export * from`."""
    s = project.js[file]
    out = [Sym(file, n) for n in s["exports"].values() if n in s["classes"]]
    for re_exp in s["reexports"] if depth < 5 else []:
        res = project.resolve_spec(file, re_exp["spec"])
        if res is None or res[0] != "file":
            continue
        if re_exp["star"]:
            out += _exported_classes(project, res[1], depth + 1)
        for name, _ in re_exp["names"]:
            hit = project.resolve_export(res[1], name)
            if isinstance(hit, Sym):
                out.append(hit)
    return out


def _router_prefixes(project: Project) -> dict[Sym, Text]:
    """`RouterModule.register([{ path, module, children }])`: controller -> its module's prefix."""
    modules: dict[Sym, JSON] = {}
    for file, s in project.js.items():
        for cls, info in s["classes"].items():
            for d in info.get("decorators", []):
                if d["name"] == "Module" and d["args"] and d["args"][0]["k"] == "obj":
                    modules[Sym(file, cls)] = d["args"][0]["props"]
    out: dict[Sym, Text] = {}

    def mount(file: str, routes: JSON, base: Text) -> None:
        for route in routes["items"] if routes["k"] == "array" else []:
            if route["k"] == "id":  # children may name a module directly: no extra path
                route = {"k": "obj", "props": {"module": route}}
            props = route.get("props", {})
            path = base
            if "path" in props:
                path = add(base, js_text(project, file, MODULE, props["path"]) or UNKNOWN)
            module = props.get("module") or {}
            target = project.resolve(file, module["name"]) if module.get("k") == "id" else None
            if isinstance(target, Sym) and target in modules:
                controllers = modules[target].get("controllers", {"k": "array", "items": []})
                for cls in _named_classes(project, target.file, controllers):
                    out[cls] = path
            mount(file, props.get("children", {"k": "other"}), path)

    for owner, props in modules.items():
        imports = props.get("imports", {})
        for item in imports.get("items", []) if imports.get("k") == "array" else []:
            if item["k"] == "call" and item.get("chain") == ["RouterModule", "register"]:
                mount(owner.file, (item["args"] or [{"k": "other"}])[0], NONE)
    return out


def _guard_id(ctx: LinkContext, file: str, desc: JSON, at: int) -> str | None:
    project = ctx.project
    name: str | None = None
    if desc["k"] == "id":
        name = desc["name"]
    elif desc["k"] == "call" and desc.get("chain"):
        name = desc["chain"][0]
    elif desc["k"] == "member":
        name = ".".join(desc["chain"])
    if not name:
        return None
    target = project.resolve(file, name.split(".")[0])
    if isinstance(target, Sym) and target.name in project.js[target.file]["classes"]:
        cls = project.js[target.file]["classes"][target.name]
        mid = f"middleware:{target.file}#{target.name}"
        ev = [ctx.ev(target.file, cls["line"], cls["end"])]
        attrs = {"file": target.file, "framework": FRAMEWORK, "name": target.name}
        return ctx.node(mid, "middleware", target.name, ev, attrs)
    mid = f"middleware:{file}#{name}"
    attrs = {"file": file, "framework": FRAMEWORK, "name": name}
    return ctx.node(mid, "middleware", name, [ctx.ev(file, at)], attrs, confidence=0.8)


def link(ctx: LinkContext) -> None:
    project = ctx.project
    prefix = NONE
    global_guards: list[tuple[str, JSON, int]] = []
    for file, raw in sorted(project.raw.items()):
        nest = raw.get("nestjs", {})
        if nest.get("prefixes") and prefix == NONE:
            desc, _, scope = nest["prefixes"][0]
            prefix = js_text(project, file, scope, desc) or UNKNOWN
        for name, at in nest.get("guards", []):
            global_guards.append((file, {"k": "id", "name": name}, at))
    found = False
    mounted = _router_prefixes(project)
    for file, s in sorted(project.js.items()):
        for cls, info in sorted(s["classes"].items()):
            ctrl = next((d for d in info.get("decorators", []) if d["name"] == "Controller"), None)
            if ctrl is None:
                continue
            origin = project.resolve(file, "Controller")
            if not (isinstance(origin, Pkg) and origin.package == "@nestjs/common"):
                continue
            base = add(prefix, mounted.get(Sym(file, cls), NONE))
            base = add(base, _path(project, file, ctrl["args"]))
            class_guards = [
                (file, a, d["line"])
                for d in info.get("decorators", [])
                if d["name"] == "UseGuards"
                for a in d["args"]
            ]
            for method, m in sorted(info.get("methods", {}).items()):
                decos = m.get("decorators", [])
                verb = next((d for d in decos if d["name"] in HTTP), None)
                key: FnKey = (file, f"{cls}.{method}")
                if verb is None or key[1] not in s["scopes"]:
                    continue
                local = _path(project, file, verb["args"])
                path, conf = add(base, ("*", 0.0) if local == UNKNOWN else local)
                dynamic = conf == 0.0  # a prefix or path the source doesn't spell out
                inferred = conf <= MAYBE_CONF
                http = HTTP[verb["name"]]
                route_id = f"route:{http} {path}"
                attrs: JSON = {
                    "method": http,
                    "path": path,
                    "framework": FRAMEWORK,
                    "kind": "api",
                    "handlerRef": ctx.mark(key, "handler"),
                }
                if dynamic:
                    attrs["dynamic"] = True
                ev = ctx.ev(file, verb["line"], m["end"])
                ctx.node(
                    route_id,
                    "route",
                    f"{http} {path}",
                    [ev],
                    attrs,
                    source="inferred" if inferred else "extracted",
                    confidence=0.4 if dynamic else conf,
                )
                ctx.edge("handles", route_id, attrs["handlerRef"], [ctx.ev(file, verb["line"])])
                method_guards = [
                    (file, a, d["line"])
                    for d in decos
                    if d["name"] == "UseGuards"
                    for a in d["args"]
                ]
                for gfile, desc, at in [*global_guards, *class_guards, *method_guards]:
                    gid = _guard_id(ctx, gfile, desc, at)
                    if gid is not None:
                        ctx.edge("guards", gid, route_id, [ctx.ev(gfile, at)])
                found = True
    if found:
        ctx.adapters.append("nestjs")
