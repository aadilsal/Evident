"""Cross-file linking. Per-file summaries in, one graph out.

Resolves module specifiers (relative, tsconfig paths, workspaces), symbols through imports and
re-exports, and which bindings come from which npm package. Adapters and the universal layer
then build nodes and edges through `LinkContext`.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from evident.models import Edge, Evidence, Node

JSON = dict[str, Any]
CODE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
MAX_EVIDENCE = 10
MAX_DEPTH = 16
# Names that signal an authentication or authorisation step (middleware, wrappers, calls).
AUTH_RE = re.compile(
    r"(?i)(auth|session|jwt|token|protect|guard|login|logged|permission|current_?user|"
    r"require_?user|clerk|passport|acl|rbac|role|isadmin|is_?staff)"
)


@dataclass(frozen=True)
class Sym:
    """A name defined at module level in a first-party file."""

    file: str
    name: str


@dataclass(frozen=True)
class Pkg:
    """A binding imported from an npm package (or an unresolvable specifier)."""

    package: str
    imported: str


@dataclass(frozen=True)
class Ns:
    """A namespace / CommonJS module object for a first-party file."""

    file: str


Target = Sym | Pkg | Ns
FnKey = tuple[str, str]  # (file, scope key)
MODULE_SCOPE = "<module>"
# Static methods that hand out the one instance of their class.
SINGLETONS = frozenset({"getInstance", "get_instance", "instance", "shared", "getSingleton"})
_GENERIC = re.compile(r"^(?:[\w.]+<\s*)?([A-Za-z_$][\w$]*)")


def package_name(spec: str) -> str:
    spec = spec.removeprefix("node:")
    parts = spec.split("/")
    return "/".join(parts[:2]) if spec.startswith("@") and len(parts) > 1 else parts[0]


def _norm(path: str) -> str | None:
    p = posixpath.normpath(path)
    if p.startswith("../") or p == ".." or p.startswith("/"):
        return None
    return "" if p == "." else p


class Project:
    def __init__(self, raw: dict[str, JSON]) -> None:
        self.raw = raw
        # Every code module (JS/TS and Python) in one table; the summaries share a shape.
        self.js: dict[str, JSON] = {
            p: r["js"] if "js" in r else r["py"] for p, r in raw.items() if "js" in r or "py" in r
        }
        self._py_index: dict[str, list[str]] = {}
        for path in self.js:
            if path.endswith(".py"):
                parts = path[:-3].split("/")
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                for i in range(len(parts)):
                    self._py_index.setdefault(".".join(parts[i:]), []).append(path)
        self.packages: dict[str, JSON] = {
            posixpath.dirname(p): r["package"] for p, r in raw.items() if "package" in r
        }
        self.tsconfigs: dict[str, JSON] = {
            p: r["tsconfig"] for p, r in raw.items() if "tsconfig" in r
        }
        self.workspaces = {
            str(pkg["name"]): d
            for d, pkg in self.packages.items()
            if isinstance(pkg.get("name"), str)
        }
        self._imports: dict[str, dict[str, tuple[JSON, str]]] = {}
        self._spec_cache: dict[tuple[str, str], tuple[str, str] | None] = {}
        self._alias_cache: dict[str, list[tuple[str, JSON]]] = {}
        self._resolve_cache: dict[tuple[str, str], Target | None] = {}
        self._export_cache: dict[tuple[str, str], Target | None] = {}
        self._taint_cache: dict[tuple[str, str], frozenset[Pkg]] = {}

    # --- modules -----------------------------------------------------------

    def _file(self, base: str | None) -> str | None:
        if base is None:
            return None
        if base in self.js:
            return base
        for ext in CODE_EXTS:
            if base + ext in self.js:
                return base + ext
        for ext in CODE_EXTS:
            cand = posixpath.join(base, "index" + ext) if base else "index" + ext
            if cand in self.js:
                return cand
        stem, ext = posixpath.splitext(base)
        if ext in (".js", ".jsx", ".mjs", ".cjs"):
            for ts_ext in (".ts", ".tsx", ".mts", ".cts"):
                if stem + ts_ext in self.js:
                    return stem + ts_ext
        return None

    def _alias_configs(self, directory: str) -> list[tuple[str, JSON]]:
        """(config dir, merged compilerOptions) for the nearest tsconfig/jsconfig above a dir."""
        if directory in self._alias_cache:
            return self._alias_cache[directory]
        found: list[tuple[str, JSON]] = []
        d: str | None = directory
        while d is not None:
            for name in ("tsconfig.json", "jsconfig.json"):
                path = posixpath.join(d, name) if d else name
                if path in self.tsconfigs:
                    cfg = self._merged_tsconfig(path, 0)
                    if cfg.get("paths") or cfg.get("baseUrl"):
                        found.append((cfg.pop("_dir", d), cfg))
            if found:
                break
            d = None if d == "" else posixpath.dirname(d)
        d = directory
        while d is not None:
            pkg = self.packages.get(d, {})
            if pkg.get("paths"):
                found.append((d, {"paths": pkg["paths"]}))
                break
            d = None if d == "" else posixpath.dirname(d)
        self._alias_cache[directory] = found
        return found

    def _merged_tsconfig(self, path: str, depth: int) -> JSON:
        own = dict(self.tsconfigs.get(path, {}))
        own_dir = posixpath.dirname(path)
        merged: JSON = {}
        ext = own.get("extends")
        if isinstance(ext, str) and ext.startswith(".") and depth < 5:
            target = _norm(posixpath.join(own_dir, ext))
            if target is not None:
                if not target.endswith(".json"):
                    target += ".json"
                merged = self._merged_tsconfig(target, depth + 1)
        if "paths" in own or "baseUrl" in own:
            merged = {k: v for k, v in merged.items() if k not in ("paths", "baseUrl", "_dir")}
            merged["_dir"] = own_dir
        merged.update({k: v for k, v in own.items() if k in ("paths", "baseUrl")})
        merged.setdefault("_dir", own_dir)
        return merged

    def resolve_spec(self, from_file: str, spec: str) -> tuple[str, str] | None:
        """("file", path) for first-party modules, ("pkg", name) for packages."""
        key = (from_file, spec)
        if key not in self._spec_cache:
            self._spec_cache[key] = self._resolve_spec(from_file, spec)
        return self._spec_cache[key]

    def _py_module(self, from_file: str, spec: str) -> str | None:
        """Dotted (or relative) Python module -> file, preferring the one nearest the importer."""
        if spec.startswith("."):
            dots = len(spec) - len(spec.lstrip("."))
            base = posixpath.dirname(from_file)
            for _ in range(dots - 1):
                base = posixpath.dirname(base)
            rest = spec[dots:].replace(".", "/")
            target = posixpath.join(base, rest) if rest else base
            for cand in (f"{target}.py", f"{target}/__init__.py"):
                if cand in self.js:
                    return cand
            return None
        hits = self._py_index.get(spec)
        if not hits:
            return None
        here = from_file.split("/")
        return max(
            hits,
            key=lambda h: (len(posixpath.commonprefix([here, h.split("/")])), -len(h)),
        )

    def _resolve_spec(self, from_file: str, spec: str) -> tuple[str, str] | None:
        if from_file.endswith(".py"):
            hit = self._py_module(from_file, spec)
            if hit is not None:
                return ("file", hit)
            return None if spec.startswith(".") else ("pkg", spec)
        directory = posixpath.dirname(from_file)
        if spec.startswith((".", "/")):
            if spec.startswith("/"):
                return None
            hit = self._file(_norm(posixpath.join(directory, spec)))
            return ("file", hit) if hit else None
        for cfg_dir, cfg in self._alias_configs(directory):
            base = _norm(posixpath.join(cfg_dir, cfg.get("baseUrl") or "."))
            if base is None:
                continue
            for pattern, targets in (cfg.get("paths") or {}).items():
                prefix, star, suffix = pattern.partition("*")
                if star and spec.startswith(prefix) and spec.endswith(suffix):
                    middle = spec[len(prefix) : len(spec) - len(suffix) if suffix else None]
                elif not star and spec == pattern:
                    middle = ""
                else:
                    continue
                for t in targets:
                    hit = self._file(_norm(posixpath.join(base, t.replace("*", middle))))
                    if hit:
                        return ("file", hit)
            if cfg.get("baseUrl"):
                hit = self._file(_norm(posixpath.join(base, spec)))
                if hit:
                    return ("file", hit)
        for name in sorted(self.workspaces, key=len, reverse=True):
            if spec != name and not spec.startswith(name + "/"):
                continue
            root = self.workspaces[name]
            rest = spec[len(name) + 1 :]
            pkg = self.packages.get(root, {})
            bases = (
                [rest]
                if rest
                else [pkg.get(k) for k in ("main", "module", "types")] + ["src/index", "index"]
            )
            for b in bases:
                if isinstance(b, str):
                    hit = self._file(_norm(posixpath.join(root, b)))
                    if hit:
                        return ("file", hit)
            if rest:
                hit = self._file(_norm(posixpath.join(root, "src", rest)))
                if hit:
                    return ("file", hit)
        return ("pkg", package_name(spec))

    def module_deps(self, file: str) -> Iterator[tuple[str, int]]:
        """First-party files a module imports or re-exports, with the statement line."""
        s = self.js.get(file, {})
        for entry in [*s.get("imports", []), *s.get("reexports", [])]:
            res = self.resolve_spec(file, entry["spec"])
            if res is not None and res[0] == "file" and res[1] != file:
                yield res[1], entry["line"]

    # --- symbols -----------------------------------------------------------

    def imports_of(self, file: str) -> dict[str, tuple[JSON, str]]:
        if file not in self._imports:
            table: dict[str, tuple[JSON, str]] = {}
            for imp in self.js.get(file, {}).get("imports", []):
                if imp.get("default"):
                    table[imp["default"]] = (imp, "default")
                if imp.get("namespace"):
                    table[imp["namespace"]] = (imp, "*")
                for imported, local in imp.get("names", []):
                    table[local] = (imp, imported)
            self._imports[file] = table
        return self._imports[file]

    def resolve(self, file: str, name: str, depth: int = 0) -> Target | None:
        key = (file, name)
        if key in self._resolve_cache:
            return self._resolve_cache[key]
        self._resolve_cache[key] = None  # cycle guard
        result = self._resolve(file, name, depth)
        self._resolve_cache[key] = result
        return result

    def _resolve(self, file: str, name: str, depth: int) -> Target | None:
        s = self.js.get(file)
        if s is None or depth > MAX_DEPTH:
            return None
        if name.startswith("require:"):  # an inline require('x')
            spec = self.resolve_spec(file, name.removeprefix("require:"))
            if spec is None or spec[0] == "pkg":
                return Pkg(spec[1] if spec else name.removeprefix("require:"), "default")
            return self.resolve_export(spec[1], "default", depth + 1) or Ns(spec[1])
        hit = self.imports_of(file).get(name)
        if hit is not None:
            imp, imported = hit
            res = self.resolve_spec(file, imp["spec"])
            if res is None:
                return Pkg(imp["spec"], imported)
            if res[0] == "pkg":
                return Pkg(res[1], imported)
            target = res[1]
            if imported == "*":
                return Ns(target)
            if file.endswith(".py"):
                # `from pkg import mod` may name a submodule rather than an attribute.
                spec = imp["spec"]
                sub = self._py_module(file, f"{spec}{'' if spec.endswith('.') else '.'}{imported}")
                t = self.js[target]
                defined = (
                    imported in t["scopes"] or imported in t["vars"] or imported in t["classes"]
                )
                if sub is not None and not defined:
                    return Ns(sub)
            if imp.get("cjs"):
                return self.resolve_export(target, "default", depth + 1) or Ns(target)
            return self.resolve_export(target, imported, depth + 1)
        if name in s["scopes"] or name in s["vars"] or name in s["classes"]:
            return Sym(file, name)
        return None

    def resolve_export(self, file: str, exported: str, depth: int = 0) -> Target | None:
        key = (file, exported)
        if key in self._export_cache:
            return self._export_cache[key]
        self._export_cache[key] = None
        result = self._resolve_export(file, exported, depth)
        self._export_cache[key] = result
        return result

    def _resolve_export(self, file: str, exported: str, depth: int) -> Target | None:
        s = self.js.get(file)
        if s is None or depth > MAX_DEPTH:
            return None
        if file.endswith(".py"):
            # Python exports every module-level name, including imported ones.
            if exported in s["scopes"] or exported in s["vars"] or exported in s["classes"]:
                return Sym(file, exported)
            return self.resolve(file, exported, depth + 1)
        local = s["exports"].get(exported)
        if local is not None:
            return self.resolve(file, local, depth + 1) or Sym(file, local)
        for re_exp in s["reexports"]:
            res = self.resolve_spec(file, re_exp["spec"])
            for imported, alias in re_exp["names"]:
                if alias != exported:
                    continue
                if res is None or res[0] == "pkg":
                    return Pkg(res[1] if res else re_exp["spec"], imported)
                if imported == "*":
                    return Ns(res[1])
                hit = self.resolve_export(res[1], imported, depth + 1)
                cjs = imported == "default" and not file.endswith((".mjs", ".mts"))
                return hit or (Ns(res[1]) if cjs else None)
        for re_exp in s["reexports"]:
            if re_exp["star"]:
                res = self.resolve_spec(file, re_exp["spec"])
                if res is not None and res[0] == "file":
                    hit = self.resolve_export(res[1], exported, depth + 1)
                    if hit is not None:
                        return hit
        return None

    def taint(self, file: str, name: str) -> frozenset[Pkg]:
        """Packages a binding derives from (`const db = new PrismaClient()` -> @prisma/client)."""
        key = (file, name)
        if key in self._taint_cache:
            return self._taint_cache[key]
        self._taint_cache[key] = frozenset()
        target = self.resolve(file, name)
        out: set[Pkg] = set()
        if isinstance(target, Pkg):
            out.add(target)
        elif isinstance(target, Sym):
            var = self.js[target.file]["vars"].get(target.name)
            if var is not None:
                for ref in var.get("refs", []):
                    if ref != target.name:
                        out |= self.taint(target.file, ref)
        result = frozenset(out)
        self._taint_cache[key] = result
        return result

    def scope_of(self, target: Target | None, depth: int = 0) -> FnKey | None:
        """The function scope a symbol names, seeing through `const h = wrap(async () => …)`."""
        if not isinstance(target, Sym) or depth > MAX_DEPTH:
            return None
        s = self.js[target.file]
        if target.name in s["scopes"]:
            return (target.file, target.name)
        var = s["vars"].get(target.name)
        if var is None:
            return None
        if var.get("fns"):
            return (target.file, var["fns"][0])
        value = var.get("value") or {}
        if value.get("k") == "member" and len(value["chain"]) == 2:  # `user: controller.user`
            holder, prop = value["chain"]
            return self.member_scope(target.file, holder, prop, depth + 1)
        refs = var.get("refs", [])
        if len(refs) == 1 and "callee" not in var and "new" not in var:
            return self.scope_of(self.resolve(target.file, refs[0]), depth + 1)
        return None

    def local_binding(self, file: str, scope: str, name: str) -> JSON | None:
        """A function-local binding seen from a scope, searching enclosing callbacks too."""
        scopes = self.js[file]["scopes"]
        cur: str | None = scope
        while cur is not None and cur != MODULE_SCOPE:
            local = scopes.get(cur, {}).get("locals", {}).get(name)
            if local is not None:
                found: JSON = local
                return found
            cur = scopes.get(cur, {}).get("parent")
        return None

    def nested_scope(self, file: str, scope: str, name: str) -> FnKey | None:
        """What a bare name means inside a function, before the module is asked: a function
        nested in this one or an enclosing one. (file, "") when a parameter hides it;
        None when no enclosing function defines it. Class bodies don't enclose: a sibling
        method is never in scope as a bare name."""
        scopes, classes = self.js[file]["scopes"], self.js[file]["classes"]
        if not file.endswith(".py"):
            return None  # JS/TS nested functions belong to their parent's scope already
        cur = scope
        while cur and cur != MODULE_SCOPE and cur not in classes:
            info = scopes.get(cur, {})
            if f"{cur}.{name}" in scopes:
                return (file, f"{cur}.{name}")
            if name in info.get("params", []):
                return (file, "")
            cur = cur.rsplit(".", 1)[0] if "." in cur else ""
        return None

    def class_of_scope(self, file: str, scope: str) -> str | None:
        cls = scope.split(".", 1)[0] if "." in scope else None
        return cls if cls and cls in self.js[file]["classes"] else None

    def field(self, file: str, scope: str, name: str) -> JSON | None:
        """`this.<name>` inside a class method: the field or constructor parameter property."""
        cls = self.class_of_scope(file, scope)
        if cls is None:
            return None
        info = self.js[file]["classes"][cls]
        found: JSON | None = info.get("selfAttrs", {}).get(name) or info.get("fields", {}).get(name)
        return found

    def method_scope(self, cls: Target | None, method: str, depth: int = 0) -> FnKey | None:
        """A method of a first-party class, or of the first base that defines it."""
        if not isinstance(cls, Sym) or depth > MAX_DEPTH:
            return None
        info = self.js[cls.file]["classes"].get(cls.name)
        if info is None:
            return None
        key = f"{cls.name}.{method}"
        if key in self.js[cls.file]["scopes"]:
            return (cls.file, key)
        for base in info.get("bases") or ([info["extends"]] if info.get("extends") else []):
            hit = self.method_scope(self.class_ref(cls.file, base.split(".")), method, depth + 1)
            if hit is not None:
                return hit
        return None

    def class_ref(self, file: str, chain: list[str]) -> Target | None:
        """What `User` or `models.User` names, seeing through one plain alias."""
        target = self.resolve(file, chain[0])
        for part in chain[1:]:
            target = self.resolve_export(target.file, part) if isinstance(target, Ns) else None
        if isinstance(target, Sym) and target.name not in self.js[target.file]["classes"]:
            var = self.js[target.file]["vars"].get(target.name, {})
            value = var.get("value") or {}
            alias = value.get("k") == "id" and value["name"] != target.name
            if alias and not var.get("conditional"):  # a branch may pick another class
                return self.resolve(target.file, value["name"])
        return target

    def instance_class(self, target: Target | None, depth: int = 0) -> Target | None:
        """The class a module-level name is an instance of: `svc = Service()`, `alias = svc`."""
        if not isinstance(target, Sym) or depth > MAX_DEPTH:
            return None
        var = self.js[target.file]["vars"].get(target.name, {})
        ctor = var.get("new") or (var.get("callee") if target.file.endswith(".py") else None)
        callee = var.get("callee") or []
        if not ctor and len(callee) == 2 and callee[1] in SINGLETONS:
            ctor = callee[:1]  # `AuthController.getInstance()`
        if ctor:
            return self.class_ref(target.file, ctor)
        value = var.get("value") or {}
        if value.get("k") == "id" and value["name"] != target.name:
            return self.instance_class(self.resolve(target.file, value["name"]), depth + 1)
        return None

    def type_target(self, file: str, type_text: str | None) -> Target | None:
        """The class or binding a type annotation names: `UsersService`, `Repository<User>`."""
        if not type_text:
            return None
        m = _GENERIC.match(type_text.strip())
        return self.resolve(file, m.group(1)) if m else None

    def generic_arg(self, type_text: str | None) -> str | None:
        """`Repository<User>` -> "User"."""
        if not type_text or "<" not in type_text:
            return None
        inner = type_text.split("<", 1)[1].rstrip(">").strip()
        m = _GENERIC.match(inner)
        return m.group(1) if m else None

    def member_object(self, file: str, obj: str, prop: str) -> Sym | None:
        """`obj.prop` where a module exports prop: `tags.index`, `settings.LIMIT`."""
        target = self.resolve(file, obj)
        if not isinstance(target, Ns) and not (
            isinstance(target, Sym) and target.name == "default"
        ):
            return None
        member = self.resolve_export(target.file, prop)
        return member if isinstance(member, Sym) else None

    def member_scope(self, file: str, obj: str, prop: str, depth: int = 0) -> FnKey | None:
        """`obj.prop` where obj is a namespace import, an object literal or a class instance."""
        if depth > MAX_DEPTH:
            return None
        target = self.resolve(file, obj)
        if isinstance(target, Ns):
            return self.scope_of(self.resolve_export(target.file, prop), depth)
        if isinstance(target, Sym):
            s = self.js[target.file]
            if f"{target.name}.{prop}" in s["scopes"]:
                return (target.file, f"{target.name}.{prop}")
            if target.name == "default":  # CommonJS `module.exports = { fn, ... }`
                hit = self.scope_of(self.resolve_export(target.file, prop), depth)
                if hit is not None:
                    return hit
            held = s["vars"].get(target.name, {}).get("members", {}).get(prop)
            if held is not None and "." in held:  # `const api = { get: store.get }`
                holder, _, member = held.partition(".")
                return self.member_scope(target.file, holder, member, depth + 1)
            if held is not None and (held != prop or held in s["scopes"]):  # `{ get }`
                hit = self.scope_of(self.resolve(target.file, held), depth)
                if hit is not None:
                    return hit
            return self.method_scope(target, prop) or self.method_scope(
                self.instance_class(target), prop
            )
        return None


# --- graph building -----------------------------------------------------------


def fn_ref(key: FnKey) -> str:
    """Placeholder id for a function whose role (handler/middleware/function) isn't final yet."""
    return f"\0fn:{key[0]}#{key[1]}"


ROLE_RANK = {"function": 0, "middleware": 1, "handler": 2}


@dataclass
class _PendingEdge:
    type: str
    src: str
    dst: str
    evidence: list[Evidence]
    attrs: JSON
    source: str
    confidence: float


Fact = tuple[
    str, str, Evidence, JSON, str, float
]  # (edge type, dst, evidence, attrs, source, conf)
Classifier = Callable[["LinkContext", str, str, JSON], Fact | None]


@dataclass
class LinkContext:
    project: Project
    sha: str
    nodes: dict[str, Node] = field(default_factory=dict)
    pending: dict[tuple[str, str, str], _PendingEdge] = field(default_factory=dict)
    roles: dict[FnKey, str] = field(default_factory=dict)
    entries: set[FnKey] = field(default_factory=set)
    auth_wrapped: set[FnKey] = field(default_factory=set)
    fn_meta: dict[FnKey, JSON] = field(default_factory=dict)  # middleware framework/name
    models: dict[str, str] = field(default_factory=dict)  # client accessor -> model name
    adapters: list[str] = field(default_factory=list)
    classifiers: list[Classifier] = field(default_factory=list)  # ORM call -> reads/writes fact
    access: dict[FnKey, list[Fact]] = field(default_factory=dict)  # adapter-found facts per fn

    def ev(self, file: str, start: int, end: int | None = None) -> Evidence:
        return Evidence(file, start, max(end or start, start), self.sha)

    def node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        evidence: Iterable[Evidence],
        attrs: JSON,
        *,
        source: str = "extracted",
        confidence: float = 1.0,
    ) -> str:
        evidence = list(evidence)
        existing = self.nodes.get(node_id)
        if existing is not None:
            existing.evidence = sorted({*existing.evidence, *evidence}, key=lambda e: e.ref)[
                :MAX_EVIDENCE
            ]
            if source == "extracted":
                existing.source = "extracted"
            existing.confidence = max(existing.confidence, confidence)
            return node_id
        self.nodes[node_id] = Node(
            node_id,
            node_type,
            label,
            sorted(set(evidence), key=lambda e: e.ref)[:MAX_EVIDENCE],
            attrs,
            "extracted" if source == "extracted" else "inferred",
            confidence,
        )
        return node_id

    def edge(
        self,
        edge_type: str,
        src: str,
        dst: str,
        evidence: Iterable[Evidence],
        attrs: JSON | None = None,
        *,
        source: str = "extracted",
        confidence: float = 1.0,
    ) -> None:
        evidence = list(evidence)
        key = (edge_type, src, dst)
        cur = self.pending.get(key)
        if cur is None:
            self.pending[key] = _PendingEdge(
                edge_type, src, dst, evidence, dict(attrs or {}), source, confidence
            )
            return
        cur.evidence = [*cur.evidence, *evidence]
        if source == "extracted":
            cur.source = "extracted"
        cur.confidence = max(cur.confidence, confidence)

    def mark(self, key: FnKey, role: str) -> str:
        if ROLE_RANK[role] > ROLE_RANK[self.roles.get(key, "function")]:
            self.roles[key] = role
        if role != "function":
            self.entries.add(key)
        return fn_ref(key)

    def fn_id(self, key: FnKey) -> str:
        return f"{self.roles.get(key, 'function')}:{key[0]}#{key[1]}"

    def real_id(self, ref: str) -> str:
        if ref.startswith("\0fn:"):
            file, _, scope = ref[4:].partition("#")
            return self.fn_id((file, scope))
        return ref

    def finish(self) -> list[Edge]:
        edges: dict[str, Edge] = {}
        for p in self.pending.values():
            src, dst = self.real_id(p.src), self.real_id(p.dst)
            if src not in self.nodes or dst not in self.nodes or src == dst:
                continue
            edge_id = f"{p.type}:{src}->{dst}"
            evidence = sorted(set(p.evidence), key=lambda e: e.ref)[:MAX_EVIDENCE]
            prev = edges.get(edge_id)
            if prev is not None:
                prev.evidence = sorted({*prev.evidence, *evidence}, key=lambda e: e.ref)[
                    :MAX_EVIDENCE
                ]
                continue
            edges[edge_id] = Edge(
                edge_id,
                p.type,
                src,
                dst,
                evidence,
                p.attrs,
                "extracted" if p.source == "extracted" else "inferred",
                p.confidence,
            )
        for n in self.nodes.values():
            ref = n.attrs.get("handlerRef")
            if isinstance(ref, str):
                n.attrs["handlerRef"] = self.real_id(ref)
        return sorted(edges.values(), key=lambda e: e.id)
