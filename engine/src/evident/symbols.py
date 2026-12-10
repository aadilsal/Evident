"""Symbol inventory: every named function, method and class, with evidence and a status.

Step 2A of full-symbol extraction: discovery only, no relationships yet. A symbol that isn't in
the inventory isn't known to be absent. Anything that looks like a definition Evident can't
see is reported (ADR-0011, failure class H):

- resolved: a definition with a location (`def f`, `class C`, `C.method`, `const f = () => …`)
- suspected: a name called like a function but bound to a call result (`h = make_handler()`)
- dynamic registration: a name bound at runtime (`globals()[x] = f`, `exports[x] = f`); there
  is nothing to name, so it's a coverage item only
"""

from __future__ import annotations

import re
import sys
from typing import Any

from evident.coverage import _Category
from evident.link import Ns, Project, Sym
from evident.models import JSON, Node
from evident.universal.js import MODULE

ANON = re.compile(r"^L\d+(@L\d+)?$")  # callbacks: no name, so not a symbol
ROLES = ("handler", "middleware", "function")


def symbol_id(file: str, name: str) -> str:
    return f"sym:{file}#{name}"


def _is_anon(scope: str) -> bool:
    return any(ANON.match(part) for part in scope.split("."))


def _kind(scope: str, classes: dict[str, Any]) -> str:
    owner = scope.rsplit(".", 1)[0] if "." in scope else ""
    return "method" if owner in classes else "function"


def _node_id(file: str, scope: str, ids: set[str]) -> str | None:
    return next((i for r in ROLES if (i := f"{r}:{file}#{scope}") in ids), None)


def _called_names(project: Project) -> set[tuple[str, str]]:
    """(file, name) of module-level bindings that something calls like a function."""
    out: set[tuple[str, str]] = set()
    for file, s in project.js.items():
        for info in s.get("scopes", {}).values():
            for call in info.get("calls", []):
                chain = call["c"]
                if len(chain) != 1:
                    continue
                target = project.resolve(file, chain[0])
                if isinstance(target, Sym):
                    out.add((target.file, target.name))
    return out


def inventory(project: Project, nodes: list[Node]) -> tuple[list[JSON], JSON]:
    """Symbols (resolved and suspected) for the graph, and the `symbols` coverage category."""
    ids = {n.id for n in nodes}
    called = _called_names(project)
    cat = _Category()
    symbols: list[JSON] = []
    objects: list[JSON] = []
    factories: list[tuple[JSON, str, list[str]]] = []
    for file, s in sorted(project.js.items()):
        classes: dict[str, Any] = s.get("classes", {})
        scopes: dict[str, Any] = s.get("scopes", {})
        for name, info in sorted(classes.items()):
            symbols.append(
                {
                    "id": symbol_id(file, name),
                    "kind": "class",
                    "name": name,
                    "file": file,
                    "line": info["line"],
                    "endLine": max(info.get("end", info["line"]), info["line"]),
                    "status": "resolved",
                }
            )
            cat.hit()
        for scope, info in sorted(scopes.items()):
            if scope == MODULE or _is_anon(scope):
                continue
            entry: JSON = {
                "id": symbol_id(file, scope),
                "kind": _kind(scope, classes),
                "name": scope,
                "file": file,
                "line": info["line"],
                "endLine": max(info.get("end", info["line"]), info["line"]),
                "status": "resolved",
            }
            node_id = _node_id(file, scope, ids)
            if node_id is not None:
                entry["nodeId"] = node_id
            symbols.append(entry)
            cat.hit()
        # Module-level objects and constants: read by name elsewhere, so a change to one reaches
        # its readers. Not counted in coverage, which is about functions and classes.
        for name, var in sorted(s.get("vars", {}).items()):
            called_here = (file, name) in called and (var.get("callee") or var.get("new"))
            if name in scopes or name in classes or name == "default" or f"model:{name}" in ids:
                continue
            if called_here and not var.get("fns"):
                continue  # the suspected bindings below
            wrapped = bool(var.get("fns"))  # `const h = wrap(async () => …)`: still a function
            objects.append(
                {
                    "id": symbol_id(file, name),
                    "kind": "function" if wrapped else "binding",
                    "name": name,
                    "file": file,
                    "line": var["line"],
                    "endLine": max(var.get("end", var["line"]), var["line"]),
                    "status": "resolved",
                }
            )
        for name, var in sorted(s.get("vars", {}).items()):
            if (file, name) not in called or var.get("fns") or name in scopes or name in classes:
                continue
            if not var.get("callee") and not var.get("new"):
                continue  # bound to something we can read (a literal, another name)
            if f"model:{name}" in ids:  # `User = mongoose.model('User')`: the ORM adapter read it
                symbols.append(
                    {
                        "id": symbol_id(file, name),
                        "kind": "binding",
                        "name": name,
                        "file": file,
                        "line": var["line"],
                        "endLine": max(var.get("end", var["line"]), var["line"]),
                        "status": "resolved",
                        "nodeId": f"model:{name}",
                    }
                )
                cat.hit()
                continue
            symbols.append(
                {
                    "id": symbol_id(file, name),
                    "kind": "binding",
                    "name": name,
                    "file": file,
                    "line": var["line"],
                    "endLine": max(var.get("end", var["line"]), var["line"]),
                    "status": "suspected",
                    "reason": "dynamic-definition",
                }
            )
            cat.miss("dynamic-definition", file, var["line"], subject=name)
            factories.append((symbols[-1], file, var.get("callee") or var.get("new") or []))
        for at in s.get("dynDefs", []):
            cat.miss("dynamic-registration", file, at)
    # Which function makes each suspected binding (`h = make_handler()`), when it's first-party:
    # a change to the factory may change the binding (impact: possible, low).
    ids_known = {x["id"] for x in symbols}
    for entry, file, callee in factories:
        target = project.resolve(file, callee[0]) if len(callee) == 1 else None
        if isinstance(target, Sym) and symbol_id(target.file, target.name) in ids_known:
            entry["factory"] = symbol_id(target.file, target.name)
    return symbols + [o for o in objects if o["id"] not in ids_known], cat.to_dict()


def is_object(sym: JSON) -> bool:
    """A module-level object or constant (not a model, not a suspected function)."""
    return sym["kind"] == "binding" and sym["status"] == "resolved" and "nodeId" not in sym


# --- Step 2B: relations ----------------------------------------------------------------------


def _ev(file: str, start: int, end: int, sha: str) -> JSON:
    return {"file": file, "startLine": start, "endLine": max(end, start), "sha": sha}


def _owner(file: str, scope: str, scopes: dict[str, Any], known: set[str]) -> str:
    """The symbol a scope's calls belong to: itself, its nearest named parent, or the module."""
    cur: str | None = scope
    while cur is not None and cur != MODULE:
        if symbol_id(file, cur) in known:
            return symbol_id(file, cur)
        parent = scopes.get(cur, {}).get("parent")
        cur = parent if isinstance(parent, str) else (cur.rsplit(".", 1)[0] if "." in cur else None)
    return f"module:{file}"


def _hidden(scopes: dict[str, Any], scope: str, name: str) -> bool:
    """A parameter or local of this function, or of one around it, hides the module's name."""
    cur: str | None = scope
    while cur is not None and cur != MODULE:
        info = scopes.get(cur, {})
        if name in info.get("bound", {}) or name in info.get("params", []):
            return True
        parent = info.get("parent")
        cur = parent if isinstance(parent, str) else (cur.rsplit(".", 1)[0] if "." in cur else None)
    return False


def _py_external(project: Project, spec: str) -> bool:
    """A Python absolute import of the stdlib or a declared dependency. The resolver can match
    `import logging` to a first-party `app/core/logging.py`; that isn't a first-party relation."""
    if spec.startswith("."):
        return False
    top = spec.split(".")[0]
    declared = {
        d.lower().replace("-", "_") for raw in project.raw.values() for d in raw.get("pyDeps", [])
    }
    return top in sys.stdlib_module_names or top.lower() in declared


def _import_spec(project: Project, file: str, name: str) -> str | None:
    hit = project.imports_of(file).get(name)
    return hit[0]["spec"] if hit else None


def _alias(project: Project, file: str, name: str, known: set[str]) -> str | bool | None:
    """A module-level alias of a first-party symbol (`U = UserModel`): the symbol it names;
    False when a branch picks it (`Torrent = NyaaTorrent` / `SukebeiTorrent`); None otherwise,
    including aliases of package names (`Schema = mongoose.Schema`), which are out of scope."""
    var = project.js.get(file, {}).get("vars", {}).get(name)
    if var is None or var.get("callee") or var.get("new") or var.get("fns"):
        return None
    if var.get("conditional"):
        return False
    value = var.get("value") or {}
    if value.get("k") != "id":
        return None
    target = project.resolve(file, value["name"])
    if isinstance(target, Sym) and symbol_id(target.file, target.name) in known:
        return symbol_id(target.file, target.name)
    return None


def _reference_target(
    project: Project, file: str, scope: str, chain: list[str], known: set[str]
) -> str | None:
    """The symbol a value reference names: `helper`, `auth.user`, `self._chat`, `models.User`."""
    from evident.universal.build import call_target

    if len(chain) == 1:
        # A closure handed on inside its parent: `run(_override_target)` in `outer`.
        nested = project.nested_scope(file, scope, chain[0])
        if nested is not None:
            return symbol_id(*nested) if nested[1] and symbol_id(*nested) in known else None
        head = project.resolve(file, chain[0])
        if not isinstance(head, Sym):
            return None
        sid = symbol_id(head.file, head.name)
        if sid in known:
            return sid
        alias = _alias(project, head.file, head.name, known)
        return alias if isinstance(alias, str) else None
    key = call_target(project, file, scope, chain) if scope in project.js[file]["scopes"] else None
    if key is not None and symbol_id(*key) in known:
        return symbol_id(*key)
    head = project.resolve(file, chain[0])
    if isinstance(head, Ns) and len(chain) == 2:
        member = project.resolve_export(head.file, chain[1])
        if isinstance(member, Sym) and symbol_id(member.file, member.name) in known:
            return symbol_id(member.file, member.name)
    return None


def relations(project: Project, symbols: list[JSON], sha: str) -> tuple[list[JSON], JSON]:
    """contains / imports / calls between symbols, each with evidence and a status (ADR-0011,
    docs/edge-taxonomy.md). Calls into packages and built-ins aren't first-party relationships
    and aren't counted; a first-party call Evident can't resolve is kept as unresolved."""
    from evident.universal.build import call_target  # build imports the linker; import late

    # Module-level names that aren't definitions: objects, constants and wrapped functions.
    objects = {
        sym["id"]: sym
        for sym in symbols
        if is_object(sym)
        or (
            sym["kind"] == "function"
            and sym["name"] not in project.js[sym["file"]].get("scopes", {})
        )
    }
    by_id = {sym["id"]: sym for sym in symbols if sym["id"] not in objects}
    known = set(by_id)
    resolved: dict[tuple[str, str, str], JSON] = {}
    unresolved: list[JSON] = []
    calls = _Category()

    def link(kind: str, src: str, dst: str, ev: JSON) -> None:
        rel = resolved.setdefault(
            (kind, src, dst),
            {"type": kind, "from": src, "to": dst, "status": "resolved", "evidence": []},
        )
        if ev not in rel["evidence"]:  # every line: each may register a different route
            rel["evidence"].append(ev)

    def built_at(file: str, at: int) -> str | None:
        """The module-level object whose definition covers this line (innermost)."""
        hits = [o for o in spans.get(file, []) if o["line"] <= at <= o["endLine"]]
        best = min(hits, key=lambda o: o["endLine"] - o["line"], default=None)
        return best["id"] if best is not None else None

    def use(kind: str, src: str, dst: str, ev: JSON) -> None:
        """A use, and when it's module-level code building an object, that object's use too."""
        link(kind, src, dst, ev)
        if src.startswith("module:"):
            owner = built_at(ev["file"], ev["startLine"])
            if owner is not None and owner != dst:
                link(kind, owner, dst, ev)

    def instantiate(src: str, cls: Sym, ev: JSON) -> None:
        """`Foo()` runs Foo's constructor, its own or the first-party base's."""
        use("calls", src, symbol_id(cls.file, cls.name), ev)
        name = "__init__" if cls.file.endswith(".py") else "constructor"
        ctor = project.method_scope(cls, name)
        if ctor is not None and symbol_id(*ctor) in known:
            use("calls", src, symbol_id(*ctor), ev)

    spans: dict[str, list[JSON]] = {}
    for o in objects.values():
        spans.setdefault(o["file"], []).append(o)

    def unknown(kind: str, src: str, reason: str, ev: JSON, subject: str = "") -> None:
        rel: JSON = {"type": kind, "from": src, "status": "unresolved", "reason": reason}
        if subject:
            rel["subject"] = subject[:300]
        rel["evidence"] = [ev]
        unresolved.append(rel)

    for file, s in sorted(project.js.items()):
        scopes: dict[str, Any] = s.get("scopes", {})

        # contains: class -> method, function -> nested function
        for scope, info in scopes.items():
            if "." not in scope or _is_anon(scope):
                continue
            outer = scope.rsplit(".", 1)[0]
            src, dst = symbol_id(file, outer), symbol_id(file, scope)
            if src in known and dst in known:
                link("contains", src, dst, _ev(file, info["line"], info.get("end", 0), sha))

        # imports: module -> the symbol each imported name lands on
        for imp in s.get("imports", []):
            res = project.resolve_spec(file, imp["spec"])
            if res is None or res[0] != "file":
                continue
            wanted = [n for n, _ in imp.get("names", [])]
            if imp.get("default") and not file.endswith(".py"):
                wanted.append("default")
            for name in wanted:
                ev = _ev(file, imp["line"], imp["line"], sha)
                target = project.resolve_export(res[1], name)
                if target is None and file.endswith(".py") and _py_external(project, imp["spec"]):
                    continue
                if target is None:
                    unknown(
                        "imports", f"module:{file}", "unknown-export", ev, f"{imp['spec']}:{name}"
                    )
                elif isinstance(target, Sym) and symbol_id(target.file, target.name) in known:
                    link("imports", f"module:{file}", symbol_id(target.file, target.name), ev)

        # What a class body uses: field types, defaults, validators (`[check_email]`).
        for cls_name, info in s.get("classes", {}).items():
            cid = symbol_id(file, cls_name)
            for name, at in info.get("uses", {}).items():
                used = project.resolve(file, name)
                if not isinstance(used, Sym):
                    continue
                uid = symbol_id(used.file, used.name)
                if uid in known and uid != cid:
                    link("references", cid, uid, _ev(file, at, at, sha))
                elif uid in objects:
                    link("reads", cid, uid, _ev(file, at, at, sha))

        # calls
        imported = project.imports_of(file)
        for scope, info in scopes.items():
            src = _owner(file, scope, scopes, known)
            for name, lines in info.get("reads", {}).items():
                if _hidden(scopes, scope, name):
                    continue
                read = project.resolve(file, name)
                if isinstance(read, Sym) and symbol_id(read.file, read.name) in objects:
                    for at in lines:
                        oid = symbol_id(read.file, read.name)
                        if built_at(file, at) != oid or not src.startswith("module:"):
                            use("reads", src, oid, _ev(file, at, at, sha))
            # references: a first-party symbol handed on as a value, not called
            for ref_chain, at in info.get("vrefs", []):
                referred = _reference_target(project, file, scope, ref_chain, known)
                if referred is None and len(ref_chain) == 2:
                    held = project.member_object(file, ref_chain[0], ref_chain[1])
                    if held is not None and symbol_id(held.file, held.name) in objects:
                        use("reads", src, symbol_id(held.file, held.name), _ev(file, at, at, sha))
                if referred is not None and referred != src:
                    use("references", src, referred, _ev(file, at, at, sha))
            for at in info.get("dynCalls", []):
                calls.miss("dynamic-dispatch", file, at)
                unknown("calls", src, "dynamic-dispatch", _ev(file, at, at, sha))
            for call in info.get("calls", []):
                chain: list[str] = call["c"]
                ev = _ev(file, call["l"], call.get("e", call["l"]), sha)
                key = call_target(project, file, scope, chain) if scope in scopes else None
                if key is not None and symbol_id(*key) in known:
                    if symbol_id(*key) != src:
                        calls.hit()
                        use("calls", src, symbol_id(*key), ev)
                    continue
                head = project.resolve(file, chain[0])
                text = ".".join(chain)
                if len(chain) == 1 and isinstance(head, Sym):
                    target_id = symbol_id(head.file, head.name)
                    sym = by_id.get(target_id)
                    if sym is not None and sym["kind"] == "class":
                        calls.hit()  # `Foo()` / `new Foo()`: instantiation
                        instantiate(src, head, ev)
                    elif sym is not None and sym["status"] == "suspected":
                        calls.miss("dynamic-definition", file, call["l"], subject=text)
                        unknown("calls", src, "dynamic-definition", ev, text)
                    elif sym is None:
                        alias = _alias(project, head.file, head.name, known)
                        if isinstance(alias, str):
                            calls.hit()
                            use("calls", src, alias, ev)
                        elif alias is False:
                            calls.miss("indirect-binding", file, call["l"], subject=text)
                            unknown("calls", src, "indirect-binding", ev, text)
                elif len(chain) == 1 and head is None and chain[0] in imported:
                    imp, _ = imported[chain[0]]
                    res = project.resolve_spec(file, imp["spec"])
                    external = file.endswith(".py") and _py_external(project, imp["spec"])
                    if res is not None and res[0] == "file" and not external:
                        calls.miss("unknown-export", file, call["l"], subject=text)
                        unknown("calls", src, "unknown-export", ev, text)
                elif (
                    len(chain) == 2
                    and isinstance(head, (Ns, Sym))
                    and chain[0] != "this"
                    and not chain[1].startswith("__")  # `__subclasses__()`: the runtime's
                ):
                    spec = _import_spec(project, file, chain[0])
                    if spec and file.endswith(".py") and _py_external(project, spec):
                        continue
                    if isinstance(head, Ns):
                        member = project.resolve_export(head.file, chain[1])
                        if isinstance(member, Sym) and symbol_id(member.file, member.name) in known:
                            calls.hit()  # `models.Ban(...)`: a class or function via its module
                            if by_id[symbol_id(member.file, member.name)]["kind"] == "class":
                                instantiate(src, member, ev)
                            else:
                                use("calls", src, symbol_id(member.file, member.name), ev)
                            continue
                        alias = _alias(project, head.file, chain[1], known)
                        if isinstance(alias, str):
                            calls.hit()
                            use("calls", src, alias, ev)
                        elif alias is False:
                            calls.miss("indirect-binding", file, call["l"], subject=text)
                            unknown("calls", src, "indirect-binding", ev, text)
                        elif head.file != file:
                            calls.miss("unresolved-member", file, call["l"], subject=text)
                            unknown("calls", src, "unresolved-member", ev, text)
                        continue
                    sym = by_id.get(symbol_id(head.file, head.name))
                    info = project.js[head.file].get("classes", {}).get(head.name, {})
                    if (
                        sym is not None
                        and sym["kind"] == "class"
                        and not (info.get("bases") or info.get("extends"))
                    ):  # a class with a base may inherit the member from a package
                        calls.miss("unresolved-member", file, call["l"], subject=text)
                        unknown("calls", src, "unresolved-member", ev, text)
    rels = sorted(resolved.values(), key=lambda r: (r["type"], r["from"], r["to"]))
    rels += sorted(
        unresolved,
        key=lambda r: (r["evidence"][0]["file"], r["evidence"][0]["startLine"], r["type"]),
    )
    return rels, calls.to_dict()
