"""Helpers shared by the Python adapters (FastAPI, Flask, Django, Django ORM, SQLAlchemy)."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from evident.adapters._text import (
    DEFAULT_CONF,
    MAX_DEPTH,
    MAYBE_CONF,
    UNKNOWN,
    Text,
    capped,
    composite,
)
from evident.link import (
    AUTH_RE,
    MODULE_SCOPE,
    FnKey,
    LinkContext,
    Ns,
    Pkg,
    Project,
    Sym,
)

JSON = dict[str, Any]
Key = tuple[str, str]  # (file, binding)
_FASTAPI_PARAM = re.compile(r"\{(\w+)(?::path)?\}")
_FLASK_PARAM = re.compile(r"<(?:(\w+):)?(\w+)>")


def from_package(project: Project, file: str, chain: list[str] | None, package: str) -> Pkg | None:
    """The package binding a call chain starts from, if it's `package` (or a submodule)."""
    if not chain:
        return None
    target = project.resolve(file, chain[0])
    if isinstance(target, Pkg) and (
        target.package == package or target.package.startswith(package + ".")
    ):
        return target
    return None


def fastapi_path(path: str) -> str:
    """`/items/{item_id}` -> `/items/:item_id`; `{p:path}` -> `:p*`."""
    return _FASTAPI_PARAM.sub(
        lambda m: f":{m.group(1)}" + ("*" if ":path" in m.group(0) else ""), path
    )


def flask_path(path: str) -> str:
    """`/users/<int:user_id>` -> `/users/:user_id`; `<path:p>` -> `:p*`."""
    return _FLASK_PARAM.sub(
        lambda m: f":{m.group(2)}" + ("*" if m.group(1) == "path" else ""), path
    )


def ref(chain: list[str]) -> JSON:
    """A dotted chain as an argument descriptor."""
    return {"k": "id", "name": chain[0]} if len(chain) == 1 else {"k": "member", "chain": chain}


def const_text(
    project: Project, file: str, scope: str, desc: JSON | None, depth: int = 0
) -> Text | None:
    """The string an expression stands for, followed through constants, settings classes,
    f-strings and env defaults. None when the source doesn't say."""
    if not desc or depth > MAX_DEPTH:
        return None
    got = composite(desc, lambda d: const_text(project, file, scope, d, depth + 1))
    if got is not None:
        return got
    k = desc.get("k")
    if k == "id":
        return _name_text(project, file, scope, desc["name"], depth + 1)
    if k == "member" and len(desc.get("chain") or []) >= 2:
        owner = _owner(project, file, scope, desc["chain"][:-1], depth + 1)
        return _attr_text(project, owner, desc["chain"][-1], depth + 1) if owner else None
    if k == "call":
        return _call_text(project, file, scope, desc, depth + 1)
    return None


def _call_text(project: Project, file: str, scope: str, desc: JSON, depth: int) -> Text | None:
    """`os.getenv("P", "/api")`, `config("P", default="/api")`, `Field("/api")`, `str(x)`."""
    chain, args, kw = desc.get("chain") or [], desc.get("args") or [], desc.get("kw") or {}
    name = ".".join(chain)
    fallback: JSON | None = None
    if name in ("os.getenv", "getenv", "os.environ.get", "environ.get"):
        fallback = kw.get("default") or (args[1] if len(args) > 1 else None)
    elif chain[-1:] == ["Field"]:
        fallback = kw.get("default") or (args[0] if args else None)
    elif chain[-1:] == ["config"]:
        fallback = kw.get("default")
    elif name == "str" and len(args) == 1:
        return const_text(project, file, scope, args[0], depth)
    got = const_text(project, file, scope, fallback, depth)
    return capped(got, DEFAULT_CONF)


def _name_text(project: Project, file: str, scope: str, name: str, depth: int) -> Text | None:
    info = project.local_binding(file, scope, name)
    at = file
    if info is None:
        params = project.js[file]["scopes"].get(scope, {})
        if name in params.get("params", []):
            default = params.get("defaults", {}).get(name)
            got = const_text(project, file, scope, default, depth)
            return capped(got, MAYBE_CONF)
        target = project.resolve(file, name)
        if not isinstance(target, Sym):
            return None
        at, scope = target.file, MODULE_SCOPE
        info = project.js[at]["vars"].get(target.name)
    if info is None or "value" not in info:
        return None
    got = const_text(project, at, scope, info["value"], depth + 1)
    if got is not None and info.get("conditional"):
        return (got[0], min(got[1], MAYBE_CONF))
    return got


def _owner(
    project: Project, file: str, scope: str, chain: list[str], depth: int
) -> Ns | Sym | None:
    """What `settings` / `config.settings` refers to: a module, or the class it's an instance of."""
    if depth > MAX_DEPTH:
        return None
    if chain == ["this"]:
        cls = project.class_of_scope(file, scope)
        return Sym(file, cls) if cls else None
    local = project.local_binding(file, scope, chain[0])
    head: object
    if local is not None:
        head = _instance_class(project, file, local.get("callee"), depth)
    else:
        head = _as_class(project, project.resolve(file, chain[0]), depth)
    for part in chain[1:]:
        if not isinstance(head, Ns):
            return None
        head = _as_class(project, project.resolve_export(head.file, part), depth)
    return head if isinstance(head, Ns | Sym) else None


def _as_class(project: Project, target: object, depth: int) -> object:
    """A class stays itself; a module-level instance becomes its class."""
    if not isinstance(target, Sym) or target.name in project.js[target.file]["classes"]:
        return target
    var = project.js[target.file]["vars"].get(target.name) or {}
    return _instance_class(project, target.file, var.get("callee"), depth)


def _instance_class(
    project: Project, file: str, callee: list[str] | None, depth: int
) -> Sym | None:
    """The class a call makes: `Settings()`, or a factory's return type / returned constructor."""
    if not callee or depth > MAX_DEPTH:
        return None
    cls = class_of(project, file, ref(callee))
    if cls is not None:
        return cls
    fn = fn_of(project, file, ref(callee))
    if fn is None:
        return None
    info = project.js[fn[0]]["scopes"][fn[1]]
    if info.get("retType"):
        cls = class_of(project, fn[0], ref(info["retType"].split(".")))
        if cls is not None:
            return cls
    made = list(info.get("returnCalls", []))
    for name in info.get("returns", []):
        binding = info.get("locals", {}).get(name) or project.js[fn[0]]["vars"].get(name) or {}
        made.append(binding.get("callee"))
    for c in made:
        cls = _instance_class(project, fn[0], c, depth + 1)
        if cls is not None:
            return cls
    return None


def _attr_text(project: Project, owner: Ns | Sym, attr: str, depth: int) -> Text | None:
    if depth > MAX_DEPTH:
        return None
    if isinstance(owner, Ns):
        return _name_text(project, owner.file, MODULE_SCOPE, attr, depth)
    cls = project.js[owner.file]["classes"].get(owner.name)
    if cls is None:
        return None
    held = {**cls.get("selfAttrs", {}), **cls.get("fields", {})}
    if attr in held:
        value = held[attr].get("value")
        got = const_text(project, owner.file, MODULE_SCOPE, value, depth + 1)
        return capped(got, DEFAULT_CONF)
    for base in cls.get("bases", []):
        parent = class_of(project, owner.file, ref(base.split(".")))
        got = _attr_text(project, parent, attr, depth + 1) if parent is not None else None
        if got is not None:
            return got
    return None


def prefix_of(project: Project, file: str, scope: str, desc: JSON | None) -> Text:
    """An optional prefix argument: absent means none, unresolvable means UNKNOWN."""
    if desc is None:
        return ("", 1.0)
    return const_text(project, file, scope, desc) or UNKNOWN


def add(base: Text, *parts: Text) -> Text:
    """Joined path, as certain as its least certain part."""
    return (join(base[0], *(p[0] for p in parts)), min([base[1], *(p[1] for p in parts)]))


def expand(
    project: Project, file: str, scope: str, desc: JSON, depth: int = 0
) -> list[tuple[str, JSON]]:
    """What a registration argument stands for (file, desc): loops and literal lists unrolled."""
    if depth > 4:
        return [(file, desc)]
    k = desc.get("k")
    if k == "array":
        return [d for i in desc["items"] for d in expand(project, file, scope, i, depth + 1)]
    if k == "spread":
        return expand(project, file, scope, desc["of"], depth + 1)
    if k != "id":
        return [(file, desc)]
    info = project.js[file]["scopes"].get(scope, {})
    name = desc["name"]
    if name in info.get("loops", {}):
        return expand(project, file, scope, info["loops"][name], depth + 1)
    elems = info.get("locals", {}).get(name, {}).get("elems")
    if elems is not None:
        return [d for e in elems for d in expand(project, file, scope, e, depth + 1)]
    target = project.resolve(file, name)
    if isinstance(target, Sym):
        elems = project.js[target.file]["vars"].get(target.name, {}).get("elems")
        if elems is not None:
            at = target.file
            return [d for e in elems for d in expand(project, at, MODULE_SCOPE, e, depth + 1)]
    return [(file, desc)]


def alias_params(
    project: Project, inst_of: Callable[[str, JSON], Key | None], aliases: dict[Key, Key]
) -> None:
    """`init_app(app)` / `register_routes(app)`: the callee's parameter is the caller's instance."""
    py = [(f, s) for f, s in project.js.items() if f.endswith(".py")]
    for _ in range(4):
        before = len(aliases)
        for file, s in py:
            for info in s["scopes"].values():
                for call in info["calls"]:
                    c = call["c"]
                    for i, arg in enumerate(call.get("a", [])):
                        key = inst_of(file, arg) if arg.get("k") == "id" else None
                        fn = fn_of(project, file, ref(c)) if key and len(c) <= 2 else None
                        if key is None or fn is None:
                            continue
                        params = project.js[fn[0]]["scopes"][fn[1]].get("params", [])
                        if i < len(params) and (fn[0], params[i]) != key:
                            aliases.setdefault((fn[0], params[i]), key)
        if len(aliases) == before:
            return


def join(*parts: str) -> str:
    joined = "/" + "/".join(p.strip("/") for p in parts if p and p.strip("/"))
    return joined.rstrip("/") or "/"


def fn_of(project: Project, file: str, desc: JSON) -> FnKey | None:
    """A function a descriptor names: `handler`, `views.handler`, `Depends(get_user)`."""
    k = desc.get("k")
    if k == "id":
        return project.scope_of(project.resolve(file, desc["name"]))
    if k == "member" and len(desc["chain"]) == 2:
        return project.member_scope(file, desc["chain"][0], desc["chain"][1])
    if k == "call" and desc.get("chain") in (["Depends"], ["Security"], ["fastapi", "Depends"]):
        args = desc.get("args") or []
        return fn_of(project, file, args[0]) if args else None
    return None


def class_of(project: Project, file: str, desc: JSON) -> Sym | None:
    """A first-party class a descriptor names (`UserView`, `views.UserView`)."""
    k = desc.get("k")
    target: object = None
    if k == "id":
        target = project.resolve(file, desc["name"])
    elif k == "member" and len(desc["chain"]) == 2:
        ns = project.resolve(file, desc["chain"][0])
        if isinstance(ns, Ns):
            target = project.resolve_export(ns.file, desc["chain"][1])
    if isinstance(target, Sym) and target.name in project.js[target.file]["classes"]:
        return target
    return None


def guard_node(
    ctx: LinkContext, file: str, desc_or_name: JSON | str, at: int, framework: str
) -> str | None:
    """A middleware node for a dependency / decorator / permission class.

    First-party functions become (role) middleware; library names only when they look like auth.
    """
    project = ctx.project
    if isinstance(desc_or_name, str):
        name, key = (
            desc_or_name,
            project.scope_of(project.resolve(file, desc_or_name.split(".")[0])),
        )
    else:
        key = fn_of(project, file, desc_or_name)
        chain = desc_or_name.get("chain") or [desc_or_name.get("name", "")]
        inner = (desc_or_name.get("args") or [{}])[0] if desc_or_name.get("k") == "call" else {}
        name = inner.get("name") or ".".join(c for c in chain if c) or ""
    if key is not None:
        ctx.fn_meta.setdefault(key, {"framework": framework, "name": key[1]})
        return ctx.mark(key, "middleware")
    if name and AUTH_RE.search(name):
        mid = f"middleware:{file}#{name}"
        attrs = {"file": file, "framework": framework, "name": name}
        return ctx.node(mid, "middleware", name, [ctx.ev(file, at)], attrs, confidence=0.8)
    return None


def emit_route(
    ctx: LinkContext,
    *,
    file: str,
    method: str,
    path: str,
    framework: str,
    start: int,
    end: int,
    handler: FnKey | None,
    guards: list[tuple[str, JSON | str, int]],
    inferred: bool = False,
    dynamic: bool = False,
    conf: float = 1.0,
) -> str:
    """`conf` is how sure the path is (see `Text`); 0 means part of it isn't in the source."""
    method = method.upper()
    dynamic = dynamic or conf == 0.0
    inferred = inferred or conf <= MAYBE_CONF
    route_id = f"route:{method} {path}"
    attrs: JSON = {"method": method, "path": path, "framework": framework, "kind": "api"}
    if dynamic:
        attrs["dynamic"] = True
    if handler is not None:
        attrs["handlerRef"] = ctx.mark(handler, "handler")
    source = "inferred" if inferred or dynamic else "extracted"
    conf = 0.4 if dynamic else 0.5 if inferred else conf
    ctx.node(
        route_id,
        "route",
        f"{method} {path}",
        [ctx.ev(file, start, end)],
        attrs,
        source=source,
        confidence=conf,
    )
    if handler is not None:
        ctx.edge("handles", route_id, attrs["handlerRef"], [ctx.ev(file, start)])
    for gfile, desc, at in guards:
        gid = guard_node(ctx, gfile, desc, at, framework)
        if gid is not None:
            ctx.edge("guards", gid, route_id, [ctx.ev(gfile, at)])
    return route_id


def deco_desc(deco: JSON) -> JSON:
    """A decorator as an argument descriptor, so guards resolve like any other reference."""
    chain = deco.get("chain") or []
    if len(chain) == 1:
        return {"k": "id", "name": chain[0]}
    return {"k": "member", "chain": chain} if chain else {"k": "other"}


def str_list(desc: JSON | None) -> list[str]:
    if not desc:
        return []
    if desc.get("k") == "str":
        return [str(desc["value"])]
    if desc.get("k") == "array":
        return [str(i["value"]) for i in desc["items"] if i.get("k") == "str"]
    return []
