"""Express adapter: app/router instances, METHOD registrations, `use` mounts and middleware.

Counting rules: docs/labelling-guide.md (Routes). Full paths come from resolving every mount
prefix up to an `express()` app; routers never reached from an app keep their local path and are
marked inferred.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from typing import Any

import tree_sitter as ts

from evident.adapters._js import (
    args_of,
    binding_of,
    call_args,
    describe,
    enclosing_scope,
    js_text,
    load_query,
    walk_calls,
)
from evident.adapters._text import MAYBE_CONF, NONE, UNKNOWN, Text
from evident.link import AUTH_RE, FnKey, LinkContext, Ns, Pkg, Project, Sym
from evident.syntax import captures, chain, end_line, line, text, unwrap
from evident.universal.js import MODULE, FnKeys, callee_chain

JSON = dict[str, Any]
METHODS = frozenset({"get", "post", "put", "patch", "delete", "del", "all", "head", "options"})
CAPTURED = METHODS | {"use", "route", "register", "addHook"}  # route/register/addHook: Fastify
UNMOUNTED_CONFIDENCE = 0.5
DYNAMIC_CONFIDENCE = 0.4
PARAM_REGEX = re.compile(r"(:[A-Za-z0-9_]+)\([^)]*\)")  # /:id([0-9]+) -> /:id


CHAINABLE = METHODS | {"use", "register", "addHook", "withTypeProvider", "after"}
# Names an app or router usually goes by: which call arguments are worth recording.
_PASSED = re.compile(r"(?i)(app|router|server|fastify|express|api)$")
_LIST_KEY = re.compile(r"(?i)(path|url|prefix|route|mount|base|endpoint)")
MAX_LIST = 100


def _chain_root(node: ts.Node) -> tuple[ts.Node, ts.Node | None]:
    """Walk `a.get(...).use(...)` down to its base; stops at `.route(path)`, returned second."""
    r = unwrap(node)
    while r.type == "call_expression":
        fn = r.child_by_field_name("function")
        if fn is None or fn.type != "member_expression":
            break
        prop = text(fn.child_by_field_name("property"))
        obj = fn.child_by_field_name("object")
        if obj is None:
            break
        if prop == "route":
            return r, obj
        if prop not in CHAINABLE:
            break
        r = unwrap(obj)
    return r, None


def _chain_top(call: ts.Node) -> ts.Node:
    """The outermost call of a fluent chain, the one a binding names."""
    top = call
    while (
        top.parent is not None
        and top.parent.type == "member_expression"
        and top.parent.parent is not None
        and top.parent.parent.type == "call_expression"
    ):
        top = top.parent.parent
    return top


def _pattern(node: ts.Node) -> JSON | None:
    """A loop variable: a name, or the names it destructures into."""
    if node.type in ("required_parameter", "optional_parameter"):
        node = node.child_by_field_name("pattern") or node
    if node.type == "identifier":
        return {"var": text(node)}
    if node.type == "object_pattern":
        keys = {}
        for part in node.named_children:
            if part.type == "shorthand_property_identifier_pattern":
                keys[text(part)] = text(part)
            elif part.type == "pair_pattern":
                keys[text(part.child_by_field_name("value"))] = text(
                    part.child_by_field_name("key")
                )
        return {"keys": keys}
    if node.type == "array_pattern":
        return {"items": [text(c) for c in node.named_children]}
    return None


def _loop(node: ts.Node, fn_keys: FnKeys) -> JSON | None:
    """The `list.forEach((x) => ...)` / `for (const x of list)` a registration sits in."""
    p = node.parent
    while p is not None:
        bind: ts.Node | None = None
        over: ts.Node | None = None
        if p.type in ("arrow_function", "function_expression") and p.parent is not None:
            call = p.parent.parent if p.parent.type == "arguments" else None
            fn = call.child_by_field_name("function") if call is not None else None
            prop = fn.child_by_field_name("property") if fn is not None else None
            if fn is not None and text(prop) in ("forEach", "map"):
                over = fn.child_by_field_name("object")
                params = p.child_by_field_name("parameters")
                bind = p.child_by_field_name("parameter") or (
                    params.named_children[0] if params and params.named_children else None
                )
        elif p.type == "for_in_statement" and any(c.type == "of" for c in p.children):
            bind, over = p.child_by_field_name("left"), p.child_by_field_name("right")
        if bind is not None and over is not None:
            pattern = _pattern(bind)
            return {**pattern, "over": describe(over, fn_keys)} if pattern else None
        p = p.parent
    return None


def _lists(root: ts.Node, fn_keys: FnKeys) -> JSON:
    """Literal lists that may drive a registration loop: `[{ path: '/a', route: aRouter }]`."""
    out: JSON = {}
    stack = [root]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        if n.type != "variable_declarator":
            continue
        name, value = n.child_by_field_name("name"), n.child_by_field_name("value")
        if name is None or value is None or name.type != "identifier":
            continue
        v = unwrap(value)
        entries = [c for c in v.named_children if c.type != "comment"]
        if v.type not in ("array", "object") or not 0 < len(entries) <= MAX_LIST:
            continue
        first = entries[0]
        if v.type == "object":
            # A path -> router table, walked with Object.entries().
            keys = [text(c.child_by_field_name("key")).strip("'\"") for c in entries]
            wanted = all(k.startswith("/") for k in keys)
        elif first.type == "object":
            wanted = any(
                _LIST_KEY.search(text(c.child_by_field_name("key")))
                for c in first.named_children
                if c.type == "pair"
            ) or any(c.type == "shorthand_property_identifier" for c in first.named_children)
        else:
            wanted = first.type in ("identifier", "array")
        if wanted:
            out[text(name)] = describe(v, fn_keys)
    return out


def _passes(root: ts.Node, fn_keys: FnKeys) -> list[JSON]:
    """`routes(app)` / `require('./routes')(app)`: an app or router handed to a function."""
    out = []
    for call in walk_calls(root):
        fn = call.child_by_field_name("function")
        if call.type != "call_expression" or fn is None:
            continue
        args = [describe(a, fn_keys) if a.type == "identifier" else {} for a in call_args(call)]
        if not any(_PASSED.search(a.get("name", "")) for a in args):
            continue
        target = describe(fn, fn_keys)
        if target["k"] in ("id", "member", "require"):
            s = enclosing_scope(call, fn_keys)
            out.append({"fn": target, "args": args, "l": line(call), "s": s})
    return out


def extract(rel_path: str, tree: ts.Tree, fn_keys: FnKeys) -> JSON | None:
    q = load_query(__name__, "routes.scm", rel_path)
    if q is None:
        return None
    calls = []
    for _, caps in captures(q, tree.root_node):
        call, recv, args = caps["call"][0], caps["recv"][0], caps["args"][0]
        if text(caps["method"][0]) not in CAPTURED:
            continue
        entry: JSON = {
            "m": text(caps["method"][0]),
            "l": line(call),
            "e": end_line(call),
            "args": args_of(args, fn_keys),
            "s": enclosing_scope(call, fn_keys),
        }
        r = unwrap(recv)
        if r.type == "call_expression":
            base, routed = _chain_root(r)
            if routed is not None:
                # router.route('/x').get(a).post(b): the path is on the .route(path) call.
                route_args = base.child_by_field_name("arguments")
                first = route_args.named_children if route_args is not None else []
                entry["recv"] = chain(routed)
                entry["path"] = describe(first[0], fn_keys) if first else {"k": "other"}
            else:
                entry["l"] = line(caps["method"][0])  # each link of the chain has its own line
                if base.type == "call_expression":
                    # Router().use(...): the router is what the whole chain is bound to.
                    name = binding_of(_chain_top(call))
                    entry["base"] = callee_chain(base.child_by_field_name("function"))
                    entry["recv"] = [name] if name and entry["base"] else None
                else:
                    entry["recv"] = chain(base)
            if not entry["recv"]:
                continue
        else:
            c = chain(r)
            if not c:
                continue
            entry["recv"] = c
        loop = _loop(call, fn_keys)
        if loop is not None:
            entry["loop"] = loop
        calls.append(entry)
    out: JSON = {}
    if calls:
        out["calls"] = calls
    lists = _lists(tree.root_node, fn_keys)
    if lists:
        out["lists"] = lists
    passes = _passes(tree.root_node, fn_keys)
    if passes:
        out["passes"] = passes
    return out or None


# --- linking ------------------------------------------------------------------


# Order of registration on a router: its line, after the line of each routes(app) call around it.
Pos = tuple[int, ...]
RKey = tuple[str, str, str]  # (file, scope, binding): module-level or in a factory


@dataclass
class Route:
    file: str
    method: str
    path: JSON
    handler: JSON | None
    mws: list[tuple[str, JSON, int]]
    line: int
    end: int
    scope: str = MODULE
    pos: Pos = ()


@dataclass
class _Router:
    kind: str
    routes: list[Route] = field(default_factory=list)
    uses: list[tuple[str | None, list[tuple[str, JSON, int]], Pos]] = field(default_factory=list)
    mounts: list[tuple[Text, RKey, list[tuple[str, JSON, int]], Pos]] = field(default_factory=list)


def _router_kind(project: Project, file: str, callee: list[str] | None) -> str | None:
    if not callee:
        return None
    head = project.resolve(file, callee[0])
    if not isinstance(head, Pkg) or head.package != "express":
        return None
    if len(callee) == 1:
        if head.imported in ("default", "*"):
            return "app"
        if head.imported == "Router":
            return "router"
    if len(callee) == 2 and callee[1] == "Router" and head.imported in ("default", "*"):
        return "router"
    return None


def _callback_factory(project: Project, fn: FnKey, routers: dict[RKey, _Router]) -> bool:
    """`createRouter(cb)` that makes a router, hands it to its callback param and returns it."""
    info = project.js[fn[0]]["scopes"].get(fn[1], {})
    params = set(info.get("params", []))
    if not any(len(c["c"]) == 1 and c["c"][0] in params for c in info.get("calls", [])):
        return False
    return any((fn[0], fn[1], r) in routers for r in info.get("returns", []))


def _factory_routers(project: Project, routers: dict[RKey, _Router]) -> None:
    """`const users = createRouter((router) => { router.get(...) })`: one router per call site,
    and the callback's first parameter is that router."""
    for file, s in project.js.items():
        scopes = s["scopes"]
        for name, var in s["vars"].items():
            callee = var.get("callee")
            if not callee or len(callee) != 1 or (file, MODULE, name) in routers:
                continue
            fn = project.scope_of(project.resolve(file, callee[0]))
            if fn is None or not _callback_factory(project, fn, routers):
                continue
            for cb in var.get("fns", []):
                info = scopes.get(cb, {})
                if info.get("parent") not in (None, MODULE) or not info.get("params"):
                    continue
                key = (file, MODULE, name)
                routers.setdefault(key, _Router("router"))
                routers[(file, cb, info["params"][0])] = routers[key]  # same object: an alias


def _chained_routers(project: Project, routers: dict[RKey, _Router]) -> None:
    """`export default Router().use('/api', api)`: no call names the router but the chain does."""
    for file, raw in project.raw.items():
        for c in raw.get("express", {}).get("calls", []):
            kind = _router_kind(project, file, c.get("base"))
            if kind:
                routers.setdefault((file, c["s"], c["recv"][0]), _Router(kind))


def _passed_routers(project: Project, routers: dict[RKey, _Router]) -> dict[RKey, Pos]:
    """`routes(app)`: inside `routes`, its parameter is the caller's app. Returns, per aliased
    parameter, where in the owning file its registrations happen."""
    pos: dict[RKey, Pos] = {}
    for _ in range(4):
        before = len(routers)
        for file, raw in sorted(project.raw.items()):
            for c in raw.get("express", {}).get("passes", []):
                fn = _called_fn(project, file, c["fn"])
                params = project.js[fn[0]]["scopes"][fn[1]].get("params", []) if fn else []
                for param, arg in zip(params, c["args"], strict=False):
                    if fn is None or not param or not arg:
                        continue
                    key = _lookup(project, file, c["s"], arg["name"], routers)
                    alias = (fn[0], fn[1], param)
                    if key is not None and alias not in routers:
                        routers[alias] = routers[key]  # same object
                        pos[alias] = (*pos.get(key, ()), c["l"])
        if len(routers) == before:
            break
    return pos


def _called_fn(project: Project, file: str, desc: JSON) -> FnKey | None:
    if desc["k"] != "require":
        return fn_target(project, file, desc)
    res = project.resolve_spec(file, desc["spec"])
    if res is None or res[0] != "file":
        return None
    return project.scope_of(project.resolve_export(res[1], "default"))


def _items(project: Project, file: str, over: JSON, depth: int = 0) -> list[tuple[str, JSON]]:
    """The literal elements a registration loop runs over, with the file each is written in."""
    k = over["k"]
    if depth > 3:
        return []
    if k == "array":
        return [(file, i) for i in over["items"]]
    if k == "call" and over.get("chain") == ["Object", "entries"] and over["args"]:
        table = over["args"][0]
        if table["k"] == "id":
            file, table = _list_named(project, file, table["name"])
        return [
            (file, {"k": "array", "items": [{"k": "str", "value": key}, value]})
            for key, value in table.get("props", {}).items()
        ]
    if k == "id":
        at, value = _list_named(project, file, over["name"])
        return _items(project, at, value, depth + 1) if value["k"] != "other" else []
    return []


def _list_named(project: Project, file: str, name: str) -> tuple[str, JSON]:
    own = project.raw[file].get("express", {}).get("lists", {}).get(name)
    if own is not None:
        return (file, own)
    target = project.resolve(file, name)
    if isinstance(target, Sym):
        lists = project.raw.get(target.file, {}).get("express", {}).get("lists", {})
        if target.name in lists:
            return (target.file, lists[target.name])
    return (file, {"k": "other"})


def _bind(desc: JSON, loop: JSON, item: JSON, at: str) -> JSON:
    """`desc` with the loop variable replaced by one element of the list."""
    k = desc["k"]
    found: JSON | None = None
    name = desc["name"] if k == "id" else desc["chain"][0] if k == "member" else None
    rest: list[str] = desc["chain"][1:] if k == "member" else []
    if name is not None:
        if name == loop.get("var"):
            found = item
        elif name in loop.get("keys", {}):
            found = item.get("props", {}).get(loop["keys"][name], {"k": "other"})
        elif name in loop.get("items", []) and item["k"] == "array":
            i = loop["items"].index(name)
            found = item["items"][i] if i < len(item["items"]) else {"k": "other"}
    if found is not None:
        for key in rest:
            found = found.get("props", {}).get(key, {"k": "other"})
        return {**found, "_f": at}
    if k == "call":
        return {**desc, "args": [_bind(a, loop, item, at) for a in desc.get("args", [])]}
    for group in ("items", "parts"):
        if group in desc:
            return {**desc, group: [_bind(a, loop, item, at) for a in desc[group]]}
    return desc


def _unrolled(project: Project, file: str, call: JSON) -> list[JSON]:
    """A registration inside a loop over a literal list, once per element."""
    loop = call.get("loop")
    items = _items(project, file, loop["over"]) if loop else []
    if not loop or not items:
        return [call]
    out = []
    for at, item in items:
        bound = [_bind(a, loop, item, at) for a in call["args"]]
        if bound == call["args"]:
            return [call]  # the loop variable isn't used here
        entry = {**call, "args": bound}
        if "path" in call:
            entry["path"] = _bind(call["path"], loop, item, at)
        out.append(entry)
    return out


_PATHISH = re.compile(r"(?i)(path|prefix|url|base|endpoint|version|api)")


def _path_arg(
    project: Project, file: str, scope: str, arg: JSON, routers: dict[RKey, _Router]
) -> Text | None:
    """The mount path, if a `use` call's first argument is one; UNKNOWN if it can't be read."""
    got = js_text(project, file, scope, arg)
    if got is not None:
        return got
    if arg["k"] in ("fstr", "or"):
        return UNKNOWN
    if arg["k"] not in ("id", "member") or _router_ref(project, file, scope, arg, routers):
        return None
    if fn_target(project, file, arg) is not None:
        return None  # middleware
    name = arg["name"] if arg["k"] == "id" else arg["chain"][-1]
    return UNKNOWN if _PATHISH.search(name) and not AUTH_RE.search(name) else None


def _flatten(args: list[JSON]) -> list[JSON]:
    out: list[JSON] = []
    for a in args:
        out.extend(_flatten(a["items"]) if a["k"] == "array" else [a])
    return out


def _lookup(
    project: Project, file: str, scope: str, name: str, routers: dict[RKey, _Router]
) -> RKey | None:
    """A binding seen from a scope: its own locals, then enclosing callbacks, then the module."""
    scopes = project.js[file]["scopes"]
    cur: str | None = scope
    while cur is not None and cur != MODULE:
        if (file, cur, name) in routers:
            return (file, cur, name)
        cur = scopes.get(cur, {}).get("parent")
    target = project.resolve(file, name)
    if isinstance(target, Sym) and (target.file, MODULE, target.name) in routers:
        return (target.file, MODULE, target.name)
    return None


def _router_ref(
    project: Project, file: str, scope: str, arg: JSON, routers: dict[RKey, _Router]
) -> RKey | None:
    target: object = None
    k = arg["k"]
    if "_f" in arg:  # substituted from a list, possibly in another file
        file, scope = arg["_f"], MODULE
    if k == "id":
        return _lookup(project, file, scope, arg["name"], routers)
    if k == "require":
        res = project.resolve_spec(file, arg["spec"])
        if res is not None and res[0] == "file":
            target = project.resolve_export(res[1], "default")
    elif k == "member" and len(arg["chain"]) == 2:
        ns = project.resolve(file, arg["chain"][0])
        if isinstance(ns, Ns):
            target = project.resolve_export(ns.file, arg["chain"][1])
    elif k == "call" and arg.get("chain"):
        # A router factory: createUsersRouter(deps) -> the router its body returns.
        c = arg["chain"]
        fn: FnKey | None = None
        if len(c) == 1:
            fn = project.scope_of(project.resolve(file, c[0]))
        elif len(c) == 2:
            fn = project.member_scope(file, c[0], c[1])
        if fn is not None:
            for ret in project.js[fn[0]]["scopes"][fn[1]].get("returns", []):
                hit = _lookup(project, fn[0], fn[1], ret, routers)
                if hit is not None:
                    return hit
    if isinstance(target, Sym) and (target.file, MODULE, target.name) in routers:
        return (target.file, MODULE, target.name)
    return None


def _join(base: str, path: str) -> str:
    joined = posixpath.normpath("/" + "/".join(p.strip("/") for p in (base, path) if p.strip("/")))
    return "/" if joined in ("/", ".", "//") else joined.rstrip("/")


def add(base: Text, part: Text) -> Text:
    """Joined path, as certain as its least certain part."""
    return (_join(base[0], part[0]), min(base[1], part[1]))


def _applies(prefix: str | None, path: str | None) -> bool:
    if not prefix or prefix == "/" or path is None:
        return True
    p, pre = _join("", path), _join("", prefix)
    return p == pre or p.startswith(pre + "/")


def fn_target(project: Project, file: str, desc: JSON) -> FnKey | None:
    """The function a handler argument refers to, unwrapping `asyncHandler(fn)` style wrappers."""
    k = desc["k"]
    file = desc.get("_f", file)
    if k == "fn":
        return (file, desc["scope"]) if desc.get("scope") else None
    if k == "id":
        return project.scope_of(project.resolve(file, desc["name"]))
    if k == "member" and len(desc["chain"]) == 2:
        return project.member_scope(file, *desc["chain"])
    if k == "call":
        for inner in reversed(desc.get("args", [])):
            hit = fn_target(project, file, inner)
            if hit is not None:
                return hit
    return None


def middleware_id(
    ctx: LinkContext, file: str, desc: JSON, at_line: int, framework: str
) -> str | None:
    """A middleware node for one `use`/route argument; library middleware only if auth-like."""
    project = ctx.project
    key: FnKey | None = None
    name: str | None = None
    k = desc["k"]
    if k == "fn":
        key = (file, desc["scope"]) if desc.get("scope") else None
        name = "anonymous middleware"
    elif k == "id":
        name = desc["name"]
        key = project.scope_of(project.resolve(file, name))
    elif k == "member":
        name = ".".join(desc["chain"])
        if len(desc["chain"]) == 2:
            key = project.member_scope(file, *desc["chain"])
    elif k == "call" and desc.get("chain"):
        c = desc["chain"]
        name = ".".join(c)
        if len(c) == 1:
            key = project.scope_of(project.resolve(file, c[0]))
        elif len(c) == 2:
            key = project.member_scope(file, c[0], c[1])
    if key is not None:
        ctx.fn_meta.setdefault(key, {"framework": framework, "name": key[1]})
        return ctx.mark(key, "middleware")
    if name and AUTH_RE.search(name):
        mid = f"middleware:{file}#{name}"
        return ctx.node(
            mid,
            "middleware",
            name,
            [ctx.ev(file, at_line)],
            {"file": file, "framework": framework, "name": name},
            confidence=0.8,
        )
    return None


def link(ctx: LinkContext) -> None:
    project = ctx.project
    routers: dict[RKey, _Router] = {}
    for file, s in project.js.items():
        for name, var in s["vars"].items():
            kind = _router_kind(project, file, var.get("callee"))
            if kind:
                routers[(file, MODULE, name)] = _Router(kind)
        for scope, info in s["scopes"].items():
            for name, local in info.get("locals", {}).items():
                kind = _router_kind(project, file, local.get("callee"))
                if kind:
                    routers[(file, scope, name)] = _Router(kind)
    _chained_routers(project, routers)
    if not routers:
        return
    _factory_routers(project, routers)
    passed = _passed_routers(project, routers)
    ctx.adapters.append("express")

    for file, raw in project.raw.items():
        registrations = [
            u
            for c in raw.get("express", {}).get("calls", [])
            if len(c["recv"]) == 1 and c["m"] in METHODS | {"use"}
            for u in _unrolled(project, file, c)
        ]
        for c in registrations:
            scope = c.get("s", MODULE)
            target = _lookup(project, file, scope, c["recv"][0], routers)
            if target is None:
                continue
            r = routers[target]
            pos: Pos = (*passed.get(target, ()), c["l"])
            args = _flatten(c["args"])
            if c["m"] == "use":
                prefix = _path_arg(project, file, scope, args[0], routers) if args else None
                if prefix is not None:
                    args = args[1:]
                pending: list[tuple[str, JSON, int]] = []
                mounted = False
                for a in args:
                    child = _router_ref(project, file, scope, a, routers)
                    if child is not None:
                        r.mounts.append((prefix or NONE, child, list(pending), pos))
                        mounted = True
                    else:
                        pending.append((file, a, c["l"]))
                if not mounted and pending:
                    r.uses.append((prefix[0] if prefix else None, pending, pos))
                continue
            if "path" in c:  # router.route(path).METHOD(...handlers)
                path, handlers = c["path"], args
            else:
                if len(args) < 2:
                    continue  # app.get('setting') is a getter, not a route
                path, handlers = args[0], args[1:]
            if not handlers:
                continue
            r.routes.append(
                Route(
                    file,
                    c["m"],
                    path,
                    handlers[-1],
                    [(file, h, c["l"]) for h in handlers[:-1]],
                    c["l"],
                    c["e"],
                    scope,
                    pos,
                )
            )

    reached: set[RKey] = set()

    def walk(
        sym: RKey,
        base: Text,
        inherited: list[tuple[str, JSON, int]],
        seen: frozenset[RKey],
        inferred: bool,
    ) -> None:
        reached.add(sym)
        r = routers[sym]
        for route in sorted(r.routes, key=lambda x: (x.pos, x.line)):
            local = js_text(project, route.file, route.scope, route.path)
            mws = [*inherited]
            for prefix, use_mws, at in r.uses:
                if at < route.pos and _applies(prefix, local[0] if local else None):
                    mws.extend(use_mws)
            mws.extend(route.mws)
            emit_route(ctx, route, base, local, mws, inferred)
        for mount, child, mount_mws, at in r.mounts:
            if child in seen:
                continue
            mws = [*inherited]
            for use_prefix, use_mws, use_at in r.uses:
                if use_at < at and _applies(use_prefix, mount[0]):
                    mws.extend(use_mws)
            mws.extend(mount_mws)
            walk(child, add(base, mount), mws, seen | {child}, inferred)

    apps: set[int] = set()
    for sym, r in sorted(routers.items()):
        if r.kind == "app" and id(r) not in apps:
            apps.add(id(r))
            walk(sym, NONE, [], frozenset({sym}), False)
    walked = {id(routers[k]) for k in reached}
    for sym, r in sorted(routers.items()):
        if id(r) not in walked and (r.routes or r.mounts):
            walked.add(id(r))
            walk(sym, NONE, [], frozenset({sym}), True)


def emit_route(
    ctx: LinkContext,
    route: Route,
    base: Text,
    local: Text | None,
    mws: list[tuple[str, JSON, int]],
    inferred: bool,
    framework: str = "express",
) -> None:
    method = "DELETE" if route.method.lower() in ("delete", "del") else route.method.upper()
    full, conf = add(base, local or ("/*", 0.0))
    dynamic = conf == 0.0  # part of the path isn't in the source
    inferred = inferred or conf <= MAYBE_CONF
    path = PARAM_REGEX.sub(r"\1", full)
    route_id = f"route:{method} {path}"
    confidence = DYNAMIC_CONFIDENCE if dynamic else UNMOUNTED_CONFIDENCE if inferred else conf
    source = "inferred" if dynamic or inferred else "extracted"
    attrs: JSON = {"method": method, "path": path, "framework": framework, "kind": "api"}
    if dynamic:
        attrs["dynamic"] = True
    key = fn_target(ctx.project, route.file, route.handler) if route.handler else None
    if key is not None:
        attrs["handlerRef"] = ctx.mark(key, "handler")
    ctx.node(
        route_id,
        "route",
        f"{method} {path}",
        [ctx.ev(route.file, route.line, route.end)],
        attrs,
        source=source,
        confidence=confidence,
    )
    if key is not None:
        ctx.edge("handles", route_id, attrs["handlerRef"], [ctx.ev(route.file, route.line)])
    for file, desc, at in mws:
        mid = middleware_id(ctx, file, desc, at, framework)
        if mid is not None:
            ctx.edge("guards", mid, route_id, [ctx.ev(file, at)])
