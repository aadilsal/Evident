"""Mongoose adapter: `model('Name', schema)` definitions, schema fields, `ref` relations, and
reads/writes through model bindings (`User.find()`, `new User().save()`, `@InjectModel` fields).

Counting rules: docs/labelling-guide.md (Mongoose).
"""

from __future__ import annotations

from typing import Any

import tree_sitter as ts

from evident.adapters._js import binding_of, call_args, callee, walk_calls
from evident.link import Fact, LinkContext, Pkg, Sym
from evident.syntax import chain, end_line, line, string_value, text, unwrap
from evident.universal.js import FnKeys

JSON = dict[str, Any]
READ_OPS = frozenset(
    {
        "find",
        "findOne",
        "findById",
        "countDocuments",
        "estimatedDocumentCount",
        "exists",
        "aggregate",
        "distinct",
        "where",
    }
)
WRITE_OPS = frozenset(
    {
        "create",
        "insertMany",
        "updateOne",
        "updateMany",
        "deleteOne",
        "deleteMany",
        "replaceOne",
        "bulkWrite",
        "findOneAndUpdate",
        "findByIdAndUpdate",
        "findOneAndDelete",
        "findByIdAndDelete",
        "findOneAndReplace",
        "findByIdAndRemove",
        "findOneAndRemove",
        "save",
    }
)


def _schema_fields(obj: ts.Node) -> list[JSON]:
    fields = []
    for pair in obj.named_children:
        if pair.type != "pair":
            continue
        name = text(pair.child_by_field_name("key")).strip("'\"")
        val = pair.child_by_field_name("value")
        if val is None:
            continue
        val = unwrap(val)
        field: JSON = {"name": name, "line": line(pair)}
        target = val
        if val.type == "array" and val.named_children:
            field["list"] = True
            target = unwrap(val.named_children[0])
        if target.type == "object":
            for p in target.named_children:
                if p.type != "pair":
                    continue
                key = text(p.child_by_field_name("key")).strip("'\"")
                pv = p.child_by_field_name("value")
                if key == "type" and pv is not None:
                    field["type"] = text(pv)
                elif key == "ref" and pv is not None and string_value(pv):
                    field["ref"] = string_value(pv)
                elif key == "required" and pv is not None and text(pv) == "false":
                    field["optional"] = True
            field.setdefault("type", "Object")
        else:
            field["type"] = text(target)
        fields.append(field)
    return fields


def extract(rel_path: str, tree: ts.Tree, fn_keys: FnKeys) -> JSON | None:
    models, schemas = [], {}
    members: JSON = {}
    _schema_members(tree.root_node, fn_keys, members)
    for call in walk_calls(tree.root_node):
        c = callee(call)
        if not c:
            continue
        args = call_args(call)
        if call.type == "call_expression" and c[-1] == "model" and args:
            name = string_value(args[0])
            if not name:
                continue
            entry: JSON = {"name": name, "fn": c, "line": line(call), "end": end_line(call)}
            bind = binding_of(call)
            if bind:
                entry["bind"] = bind
            if len(args) > 1:
                schema = unwrap(args[1])
                if schema.type == "identifier":
                    entry["schema"] = text(schema)
                elif schema.type == "new_expression":
                    inner = call_args(schema)
                    if inner and unwrap(inner[0]).type == "object":
                        entry["fields"] = _schema_fields(unwrap(inner[0]))
            if len(args) > 2 and string_value(args[2]):
                entry["collection"] = string_value(args[2])
            models.append(entry)
        elif call.type == "new_expression" and c[-1] == "Schema" and args:
            bind = binding_of(call)
            obj = unwrap(args[0])
            if bind and obj.type == "object":
                schemas[bind] = {"fn": c, "line": line(call), "fields": _schema_fields(obj)}
    out: JSON = {}
    if models:
        out["models"] = models
    if schemas:
        out["schemas"] = schemas
    if members:
        out["members"] = members
    return out or None


def _schema_members(root: ts.Node, fn_keys: FnKeys, out: JSON) -> None:
    """`S.methods = {...}`, `S.statics.byEmail = fn`, `S.method('x', fn)`, and Schema options:
    {schema: {"methods" | "statics": {name: function scope}}}."""

    def put(schema: str, kind: str, name: str, fn: ts.Node) -> None:
        scope = fn_keys.get((fn.start_byte, fn.end_byte))
        if scope is not None:
            out.setdefault(schema, {}).setdefault(kind, {})[name] = scope

    def table(schema: str, kind: str, obj: ts.Node) -> None:
        for prop in obj.named_children:
            if prop.type == "method_definition":
                put(schema, kind, text(prop.child_by_field_name("name")), prop)
            elif prop.type == "pair":
                val = prop.child_by_field_name("value")
                if val is not None:
                    key = text(prop.child_by_field_name("key")).strip("'\"")
                    put(schema, kind, key, unwrap(val))

    stack = [root]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        if n.type == "assignment_expression":
            left = chain(n.child_by_field_name("left"))
            right = n.child_by_field_name("right")
            if not left or right is None or len(left) < 2 or left[1] not in ("methods", "statics"):
                continue
            if len(left) == 2 and unwrap(right).type == "object":
                table(left[0], left[1], unwrap(right))
            elif len(left) == 3:
                put(left[0], left[1], left[2], unwrap(right))
        elif n.type == "call_expression":
            c, args = callee(n), call_args(n)
            if c and len(c) == 2 and c[1] in ("method", "static") and len(args) == 2:
                name = string_value(args[0])
                if name:
                    put(c[0], f"{c[1]}s", name, unwrap(args[1]))
        elif n.type == "new_expression":
            c, args = callee(n), call_args(n)
            bind = binding_of(n)
            if c and c[-1] == "Schema" and bind and len(args) > 1:
                for prop in unwrap(args[1]).named_children:
                    key = text(prop.child_by_field_name("key")) if prop.type == "pair" else ""
                    val = prop.child_by_field_name("value")
                    if key in ("methods", "statics") and val is not None:
                        table(bind, key, unwrap(val))


def _from_mongoose(ctx: LinkContext, file: str, chain: list[str]) -> bool:
    target = ctx.project.resolve(file, chain[0])
    return isinstance(target, Pkg) and target.package == "mongoose"


def link(ctx: LinkContext) -> None:
    project = ctx.project
    bindings: dict[tuple[str, str], str] = {}
    defs: list[tuple[str, JSON]] = []
    for file, raw in project.raw.items():
        for m in raw.get("mongoose", {}).get("models", []):
            if _from_mongoose(ctx, file, m["fn"]):
                defs.append((file, m))
                if m.get("bind"):
                    bindings[(file, m["bind"])] = m["name"]
    if not defs:
        return
    ctx.adapters.append("mongoose")
    names = {m["name"] for _, m in defs}
    for file, m in defs:
        fields = m.get("fields")
        if fields is None and m.get("schema"):
            target = project.resolve(file, m["schema"])
            if isinstance(target, Sym):
                schema = project.raw[target.file].get("mongoose", {}).get("schemas", {})
                fields = schema.get(target.name, {}).get("fields")
        fields = fields or []
        attrs: JSON = {
            "tableName": m.get("collection") or m["name"].lower() + "s",
            "fields": [
                {
                    "name": f["name"],
                    "type": f.get("ref") or f.get("type", "Mixed"),
                    **({"isList": True} if f.get("list") else {}),
                    **({"isOptional": True} if f.get("optional") else {}),
                    **({"isRelation": True} if f.get("ref") in names else {}),
                }
                for f in fields
            ],
            "orm": "mongoose",
        }
        mid = f"model:{m['name']}"
        ctx.node(mid, "model", m["name"], [ctx.ev(file, m["line"], m["end"])], attrs)
        schema_file = file
        if m.get("schema"):
            target = project.resolve(file, m["schema"])
            if isinstance(target, Sym):
                schema_file = target.file
        for f in fields:
            if f.get("ref") in names and f["ref"] != m["name"]:
                ctx.edge(
                    "relates",
                    mid,
                    f"model:{f['ref']}",
                    [ctx.ev(schema_file, f["line"])],
                    {"relationField": f["name"]},
                )

    # (model name, "methods" | "statics", function name) -> its scope
    members: dict[tuple[str, str, str], tuple[str, str]] = {}
    for file, m in defs:
        target = project.resolve(file, m["schema"]) if m.get("schema") else None
        if not isinstance(target, Sym):
            continue
        own = project.raw[target.file].get("mongoose", {}).get("members", {}).get(target.name, {})
        for kind, table in own.items():
            for name, scope in table.items():
                members[(m["name"], kind, name)] = (target.file, scope)

    def member_effect(model: str, kind: str, name: str) -> tuple[str, str] | None:
        """(edge, operation) of a schema method: what it calls on `this`; a write wins."""
        key = members.get((model, kind, name))
        if key is None:
            return None
        ops = [
            c["c"][1]
            for c in project.js[key[0]]["scopes"][key[1]]["calls"]
            if len(c["c"]) == 2 and c["c"][0] == "this"
        ]
        write = next((o for o in ops if o in WRITE_OPS), None)
        read = next((o for o in ops if o in READ_OPS), None)
        return ("writes", write) if write else ("reads", read) if read else None

    def model_for(file: str, scope: str, recv: list[str]) -> tuple[str, bool] | None:
        """(model name, via an instance) for a call receiver."""
        if len(recv) == 1:
            local = project.local_binding(file, scope, recv[0])
            if local is not None and local.get("new") and len(local["new"]) == 1:
                t = project.resolve(file, local["new"][0])
                if isinstance(t, Sym) and (t.file, t.name) in bindings:
                    return bindings[(t.file, t.name)], True
                return None
            t = project.resolve(file, recv[0])
            if isinstance(t, Sym) and (t.file, t.name) in bindings:
                return bindings[(t.file, t.name)], False
        if len(recv) == 2 and recv[0] == "this":
            fld = project.field(file, scope, recv[1]) or {}
            arg = project.generic_arg(fld.get("type"))
            if arg is not None and fld.get("type", "").startswith("Model<") and arg in names:
                return arg, False
        return None

    def classify(ctx: LinkContext, file: str, scope: str, call: JSON) -> Fact | None:
        c = call["c"]
        op = c[-1]
        hit = model_for(file, scope, c[:-1]) if len(c) >= 2 else None
        if hit is None:
            return None
        model, instance = hit
        if op not in READ_OPS and op not in WRITE_OPS:
            effect = member_effect(model, "methods" if instance else "statics", op)
            if effect is None:
                return None
            ev = ctx.ev(file, call["l"], call["e"])
            return (effect[0], f"model:{model}", ev, {"operation": effect[1]}, "extracted", 1.0)
        if instance != (op == "save"):
            return None  # `.save()` only on instances; statics only on the model
        kind = "reads" if op in READ_OPS else "writes"
        ev = ctx.ev(file, call["l"], call["e"])
        return (kind, f"model:{model}", ev, {"operation": op}, "extracted", 1.0)

    ctx.classifiers.append(classify)
