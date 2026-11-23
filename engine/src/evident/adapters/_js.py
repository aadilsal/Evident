"""Helpers shared by JS/TS adapters: describing call arguments as cacheable JSON."""

from __future__ import annotations

from collections.abc import Iterator
from importlib.resources import files
from typing import Any

import tree_sitter as ts

from evident.adapters._text import MAX_DEPTH, Text, composite
from evident.link import Ns, Project, Sym
from evident.syntax import chain, grammar_for, query, string_value, text, unwrap
from evident.universal.js import FUNC_TYPES, MODULE, FnKeys, text_desc

JSON = dict[str, Any]


def load_query(package: str, name: str, rel_path: str) -> ts.Query | None:
    kind = grammar_for(rel_path)
    if kind is None:
        return None
    source = files(package).joinpath(name).read_text(encoding="utf-8")
    return query(kind, source)


def describe(node: ts.Node, fn_keys: FnKeys) -> JSON:
    """One argument as data: a function scope, an identifier, a member chain, a call, a string…"""
    n = unwrap(node)
    t = n.type
    if t in FUNC_TYPES:
        return {"k": "fn", "scope": fn_keys.get((n.start_byte, n.end_byte))}
    if t == "identifier":
        return {"k": "id", "name": text(n)}
    if t == "member_expression":
        c = chain(n)
        return {"k": "member", "chain": c} if c else {"k": "other"}
    if t == "call_expression":
        c = chain(n.child_by_field_name("function"))
        args = n.child_by_field_name("arguments")
        first = args.named_children[0] if args is not None and args.named_children else None
        if c == ["require"] and first is not None:
            spec = string_value(first)
            if spec:
                return {"k": "require", "spec": spec}
        inner = [describe(a, fn_keys) for a in args.named_children] if args is not None else []
        return {"k": "call", "chain": c, "args": inner}
    value = string_value(n)
    if value is not None:
        return {"k": "str", "value": value}
    if t == "array":
        return {"k": "array", "items": args_of(n, fn_keys)}
    if t == "object":
        props: JSON = {}
        for pair in n.named_children:
            if pair.type == "pair":
                key = text(pair.child_by_field_name("key")).strip("'\"")
                val = pair.child_by_field_name("value")
                if val is not None:
                    props[key] = describe(val, fn_keys)
            elif pair.type == "shorthand_property_identifier":
                props[text(pair)] = {"k": "id", "name": text(pair)}
            elif pair.type == "method_definition":
                props[text(pair.child_by_field_name("name"))] = {
                    "k": "fn",
                    "scope": fn_keys.get((pair.start_byte, pair.end_byte)),
                }
        return {"k": "obj", "props": props}
    if t in ("true", "false"):
        return {"k": "bool", "value": t == "true"}
    return text_desc(n) or {"k": "other"}


def js_text(
    project: Project, file: str, scope: str, desc: JSON | None, depth: int = 0
) -> Text | None:
    """The string an expression stands for, through constants, tables of them and env defaults."""
    if not desc or depth > MAX_DEPTH:
        return None
    file = desc.get("_f", file)
    got = composite(desc, lambda d: js_text(project, file, scope, d, depth + 1))
    if got is not None:
        return got
    k = desc.get("k")
    if k == "id":
        chain_, rest = [desc["name"]], []
    elif k == "member":
        chain_, rest = desc["chain"][:1], desc["chain"][1:]
    else:
        return None
    local = project.local_binding(file, scope, chain_[0]) if scope != MODULE else None
    value: JSON | None = None
    if local is not None:
        value = local.get("value")
    else:
        target = project.resolve(file, chain_[0])
        while isinstance(target, Ns) and rest:
            target, rest = project.resolve_export(target.file, rest[0]), rest[1:]
        if isinstance(target, Sym):
            file, scope = target.file, MODULE
            info = project.js[file]["vars"].get(target.name, {})
            value = info.get("value")
            if info.get("member") and value is not None:
                rest = [info["member"], *rest]  # const { prefix } = config
    for key in rest:
        if value is not None and value.get("k") in ("id", "member"):
            names = [value["name"]] if value["k"] == "id" else value["chain"]
            return js_text(
                project, file, scope, {"k": "member", "chain": [*names, *rest]}, depth + 1
            )
        value = (value or {}).get("props", {}).get(key)
        rest = rest[1:]
    return js_text(project, file, scope, value, depth + 1)


def enclosing_scope(node: ts.Node, fn_keys: FnKeys) -> str:
    """Key of the innermost function scope containing a node (the module if none)."""
    p = node.parent
    while p is not None:
        key = fn_keys.get((p.start_byte, p.end_byte))
        if key is not None:
            return key
        p = p.parent
    return MODULE


def args_of(call_args: ts.Node, fn_keys: FnKeys) -> list[JSON]:
    return [describe(a, fn_keys) for a in call_args.named_children if a.type != "comment"]


def binding_of(node: ts.Node) -> str | None:
    """Name an expression is bound to: `const X = …`, `export default …`, `module.exports = …`."""
    p = node.parent
    while p is not None and p.type in (
        "binary_expression",
        "parenthesized_expression",
        "await_expression",
        "as_expression",
        "satisfies_expression",
        "ternary_expression",
        "non_null_expression",
    ):
        p = p.parent
    if p is None:
        return None
    if p.type == "variable_declarator":
        name = p.child_by_field_name("name")
        return text(name) if name is not None and name.type == "identifier" else None
    if p.type == "export_statement":
        return "default"
    if p.type == "assignment_expression" and chain(p.child_by_field_name("left")) == [
        "module",
        "exports",
    ]:
        return "default"
    return None


def walk_calls(root: ts.Node) -> Iterator[ts.Node]:
    """Every call_expression / new_expression in a tree, iteratively."""
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type in ("call_expression", "new_expression"):
            yield n
        stack.extend(n.children)


def callee(call: ts.Node) -> list[str] | None:
    fn = call.child_by_field_name("function") or call.child_by_field_name("constructor")
    return chain(fn)


def call_args(call: ts.Node) -> list[ts.Node]:
    args = call.child_by_field_name("arguments")
    return [a for a in args.named_children if a.type != "comment"] if args is not None else []
