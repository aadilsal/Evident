"""SQLAlchemy adapter (and SQLModel): declarative models with `__tablename__`, `Column`/
`mapped_column`/`Field` columns, `relationship()` and `ForeignKey` relations, and reads/writes via
`session.query(M)`, `select/insert/update/delete(M)`, `session.get(M, id)` and
`session.add/merge/delete(M(...))`. Counting rules: docs/labelling-guide.md (SQLAlchemy).
"""

from __future__ import annotations

from typing import Any

from evident.link import Fact, LinkContext, Pkg, Project, Sym

JSON = dict[str, Any]
COLUMN_FNS = frozenset({"Column", "mapped_column", "Field", "relationship"})
STATEMENTS = {"select": "reads", "insert": "writes", "update": "writes", "delete": "writes"}
SESSION_WRITES = frozenset({"add", "merge", "delete"})
PACKAGES = ("sqlalchemy", "sqlmodel", "flask_sqlalchemy")


def _from_sqla(project: Project, file: str, name: str) -> bool:
    target = project.resolve(file, name)
    return isinstance(target, Pkg) and target.package.split(".")[0] in PACKAGES


def link(ctx: LinkContext) -> None:
    project = ctx.project
    py = {f: s for f, s in project.js.items() if f.endswith(".py")}
    bases: set[tuple[str, str]] = set()
    for f, s in py.items():
        for name, v in s["vars"].items():
            callee = v.get("callee") or []
            if callee and callee[-1] == "declarative_base" and _from_sqla(project, f, callee[0]):
                bases.add((f, name))
            if callee and callee[-1] == "SQLAlchemy" and _from_sqla(project, f, callee[0]):
                bases.add((f, f"{name}.Model"))  # flask_sqlalchemy: class User(db.Model)
        for cls, info in s["classes"].items():
            for base in info.get("bases", []):
                if base.split(".")[-1] == "DeclarativeBase" and _from_sqla(
                    project, f, base.split(".")[0]
                ):
                    bases.add((f, cls))

    def is_sqlmodel(file: str, base: str) -> bool:
        return base.split(".")[-1] == "SQLModel" and _from_sqla(project, file, base.split(".")[0])

    def is_base(file: str, base: str) -> bool:
        if is_sqlmodel(file, base):
            return True
        head, _, rest = base.partition(".")
        target = project.resolve(file, head)
        if isinstance(target, Sym):
            return (target.file, f"{target.name}.{rest}" if rest else target.name) in bases
        return False

    models: dict[tuple[str, str], JSON] = {}
    flavour: dict[tuple[str, str], str] = {}  # which kind of root a class inherits from
    named: set[tuple[str, str]] = set()  # an ancestor computes `__tablename__`
    for f, s in py.items():
        named |= {
            (f, c) for c, i in s["classes"].items() if "__tablename__" in i.get("methods", {})
        }
    changed = True
    while changed:
        changed = False
        for f, s in py.items():
            for cls, info in s["classes"].items():
                if (f, cls) in models or (f, cls) in bases:
                    continue
                for base in info.get("bases", []):
                    target = project.resolve(f, base.split(".")[0])
                    parent = (target.file, target.name) if isinstance(target, Sym) else None
                    if is_base(f, base) or parent in models:
                        models[(f, cls)] = info
                        if parent in models:
                            flavour[(f, cls)] = flavour[parent]
                        elif is_sqlmodel(f, base):
                            flavour[(f, cls)] = "sqlmodel"
                        else:
                            flavour[(f, cls)] = "flask" if base.endswith(".Model") else "orm"
                        if parent in named:
                            named.add((f, cls))
                        changed = True
                        break
    tables = {}
    concrete = {}
    for (f, cls), info in models.items():
        if (info.get("fields", {}).get("__abstract__", {}).get("value") or {}).get("value"):
            continue  # an abstract base: no table, but subclasses still inherit from it
        tname = (info.get("fields", {}).get("__tablename__", {}).get("value") or {}).get("value")
        kind = flavour[(f, cls)]
        if kind == "sqlmodel":
            # A SQLModel class without table=True is a request/response schema, not a table.
            is_table = info.get("baseKw", {}).get("table") == "True"
        else:  # Flask-SQLAlchemy names tables itself; plain SQLAlchemy needs a name
            is_table = bool(tname) or kind == "flask" or (f, cls) in named
        if is_table:
            concrete[(f, cls)] = info
            tables[str(tname or cls.lower())] = cls
    if not concrete:
        return
    ctx.adapters.append("sqlalchemy")
    names = {cls for _, cls in concrete}
    for (file, cls), info in sorted(concrete.items()):
        tname = (info.get("fields", {}).get("__tablename__", {}).get("value") or {}).get(
            "value"
        ) or cls.lower()
        fields, rels = [], []
        for fname, fld in info.get("fields", {}).items():
            value = fld.get("value", {})
            kind = (value.get("chain") or [""])[-1] if value.get("k") == "call" else ""
            if kind not in COLUMN_FNS:
                continue
            entry: JSON = {"name": fname, "type": fld.get("type") or kind}
            ref: str | None = None
            if kind == "relationship" and value.get("args"):
                a0 = value["args"][0]
                ref = a0.get("value") or a0.get("name")
                entry["isRelation"] = True
            for arg in value.get("args", []):
                if (
                    arg.get("k") == "call"
                    and (arg.get("chain") or [""])[-1] == "ForeignKey"
                    and arg.get("args")
                ):
                    fk = (arg["args"][0] or {}).get("value", "")
                    ref = tables.get(str(fk).split(".")[0]) or ref
            fk_kw = (value.get("kw", {}).get("foreign_key") or {}).get("value")
            if fk_kw:
                ref = tables.get(str(fk_kw).split(".")[0]) or ref
            if (value.get("kw", {}).get("primary_key") or {}).get("value") is True:
                entry["isId"] = True
            if ref in names:
                rels.append((fname, ref, fld["line"]))
            fields.append(entry)
        ctx.node(
            f"model:{cls}",
            "model",
            cls,
            [ctx.ev(file, info["line"], info["end"])],
            {"tableName": str(tname), "fields": fields, "orm": "sqlalchemy"},
        )
        for fname, ref, at in rels:
            if ref != cls:
                ctx.edge(
                    "relates",
                    f"model:{cls}",
                    f"model:{ref}",
                    [ctx.ev(file, at)],
                    {"relationField": fname},
                )

    def model_at(file: str, chain: list[str]) -> tuple[tuple[str, str], list[str]] | None:
        """The model a chain starts with, and what follows: `models.User.query.get`."""
        for n in (1, 2):
            target = project.class_ref(file, chain[:n]) if len(chain) >= n else None
            if isinstance(target, Sym) and (target.file, target.name) in concrete:
                return (target.file, target.name), chain[n:]
        return None

    def model_of(file: str, desc: JSON | None) -> str | None:
        """The model an argument names: `User`, `models.User`."""
        if not desc or desc.get("k") not in ("id", "member"):
            return None
        hit = model_at(file, [desc["name"]] if desc["k"] == "id" else desc["chain"])
        return hit[0][1] if hit is not None and not hit[1] else None

    def queries_cls(model: tuple[str, str], method: str, depth: int = 0) -> bool:
        """`Model.first_by(...)` where that classmethod, or one it calls, runs `cls.query...`."""
        if depth > 5:
            return False
        fn = project.method_scope(Sym(*model), method)
        if fn is None:
            return False
        for call in project.js[fn[0]]["scopes"][fn[1]].get("calls", []):
            c = call["c"]
            if c[:2] == ["this", "query"]:
                return True
            if c[-1] == "query" and (call.get("a") or [{}])[0] == {"k": "id", "name": "this"}:
                return True
            own = len(c) == 2 and c[0] == "this" and c[1] != method
            if own and queries_cls(model, c[1], depth + 1):
                return True
        return False

    def loaded(file: str, desc: JSON) -> str | None:
        """The model of a value: `User(...)`, `User.query.get(1)`, `User.by_id(1)`,
        `session.get(User, 1)`."""
        chain = desc.get("chain") or []
        hit = model_at(file, chain) if chain else None
        if hit is not None:
            model, rest = hit
            if not rest or rest[0] == "query" or (len(rest) == 1 and queries_cls(model, rest[0])):
                return model[1]
        if chain[-1:] == ["get"] and len(desc.get("args") or []) >= 2:
            return model_of(file, desc["args"][0])
        return None

    def classify(ctx: LinkContext, file: str, scope: str, call: JSON) -> Fact | None:
        if not file.endswith(".py"):
            return None
        c, args = call["c"], call.get("a", [])

        def fact(kind: str, model: str, op: str) -> Fact:
            ev = ctx.ev(file, call["l"], call["e"])
            return (kind, f"model:{model}", ev, {"operation": op}, "extracted", 1.0)

        hit = model_at(file, c)
        if hit is not None:
            model, rest = hit
            if len(rest) == 2 and rest[0] == "query":  # Flask-SQLAlchemy: Post.query.all()
                return fact("reads", model[1], rest[1])
            if len(rest) == 1 and queries_cls(model, rest[0]):
                return fact("reads", model[1], rest[0])
        if not args:
            return None
        first = model_of(file, args[0])
        if first is not None:
            if c[-1] == "query" and len(c) >= 2:
                return fact("reads", first, "query")
            if len(c) == 1 and c[0] in STATEMENTS and _from_sqla(project, file, c[0]):
                return fact(STATEMENTS[c[0]], first, c[0])
            if len(c) >= 2 and c[-1] == "get" and len(args) >= 2:
                return fact("reads", first, "get")
        if len(c) >= 2 and c[-1] in SESSION_WRITES:
            arg = args[0]
            if arg.get("k") == "id":  # session.add(x): x was built or loaded in this function
                local = project.local_binding(file, scope, arg["name"]) or {}
                arg = {"k": "call", **(local.get("value") or {}), "chain": local.get("callee")}
            written = loaded(file, arg) if arg.get("k") == "call" else None
            if written is not None:
                return fact("writes", written, c[-1])
        return None

    ctx.classifiers.append(classify)
