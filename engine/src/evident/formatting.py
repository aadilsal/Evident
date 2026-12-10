"""Is a hunk only formatting? Compares syntax, not text (failure log F-010).

`git diff -w` can't answer this safely: in Python, moving a line into an `if` is a
whitespace-only diff that changes behaviour, and a wrong "formatting only" is a silent LOW. So
both versions are parsed, and a hunk is formatting only when the tokens it touches are the same
on both sides, in the same order and at the same place in the syntax tree. Comments, docstrings,
TypeScript type declarations, quote style, optional trailing commas and JS semicolons don't
count. Anything doubtful is a change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import tree_sitter as ts

from evident.syntax import end_line, line, parse, text

Hunk = tuple[int, int, int, int]  # base start and count, head start and count

# Whitespace inside these is content, so each is compared whole.
_WHOLE = frozenset({"string", "template_string", "regex", "jsx_text", "concatenated_string"})
_SIMPLE_STRING = re.compile(r"""^([A-Za-z]*)(['"])([^'"\\\n]*)\2$""")
_IMPORTS = (
    "/program/import_statement/",
    "/module/import_statement/",
    "/module/import_from_statement/",
)
_NEVER_RUNS = frozenset(
    {"comment", "html_comment", "line_continuation", "interface_declaration",
     "type_alias_declaration"}
)  # fmt: skip
_CLOSERS = frozenset({")", "]", "}"})
# A trailing comma only means nothing in these: `x[1,]` and `(1,)` are tuples.
_COMMA_OPTIONAL = frozenset(
    {"arguments", "argument_list", "array", "list", "object", "dictionary", "set", "parameters",
     "formal_parameters", "object_pattern", "named_imports", "export_clause",
     "import_from_statement"}
)  # fmt: skip


@dataclass(frozen=True)
class Token:
    start: int  # first and last line, 1-based
    end: int
    sig: tuple[str, str]  # (types of the enclosing nodes, normalised text)


def tokens(path: str, source: str) -> list[Token] | None:
    """The file's meaningful tokens in order, or None when it doesn't parse cleanly."""
    tree = parse(path, source)
    if tree is None or tree.root_node.has_error:
        return None
    python = path.endswith(".py")
    out: list[Token] = []
    stack: list[tuple[ts.Node, str]] = [(tree.root_node, "")]
    while stack:
        node, where = stack.pop()
        declared = node.child_by_field_name("declaration")  # `export interface X`
        if (declared or node).type in _NEVER_RUNS or (python and _is_docstring(node)):
            continue
        if node.child_count and node.type not in _WHOLE:
            inside = f"{where}/{node.type}"
            stack.extend((c, inside) for c in reversed(node.children) if not _optional(c, python))
            continue
        value = text(node)
        if node.type == "string" and (m := _SIMPLE_STRING.match(value)):
            value = f"{m[1]}'{m[3]}'"  # 'a' and "a" are the same string
        if value or node.type in _WHOLE:
            out.append(Token(line(node), end_line(node), (f"{where}/{node.type}", value)))
    return out


def _is_docstring(node: ts.Node) -> bool:
    """A string standing alone as a statement: documentation, evaluated to nothing."""
    return (
        node.type == "expression_statement"
        and len(node.named_children) == 1
        and node.named_children[0].type == "string"
        and not any(c.type == "interpolation" for c in node.named_children[0].named_children)
    )


def _optional(node: ts.Node, python: bool) -> bool:
    parent = node.parent
    if parent is None:
        return False
    if node.type == ";":
        return not python and parent.type != "for_statement"
    if node.type == ",":
        after = node.next_sibling
        while after is not None and after.type == "comment":
            after = after.next_sibling
        before = node.prev_sibling
        return (
            parent.type in _COMMA_OPTIONAL
            and after is not None
            and after.type in _CLOSERS
            and before is not None
            and before.is_named  # `[a, ,]` has a hole; its commas count
        )
    return False


def formatting_hunks(
    before: list[Token] | None, after: list[Token] | None, hunks: list[Hunk]
) -> set[Hunk]:
    """The hunks that leave the code as it was. A token that spans lines counts for every line
    it's on, so an edit inside a string is an edit. The lines between hunks must read the same
    too: a lone `/*` added above a call has no tokens of its own, but it removes the call."""
    if before is None or after is None:
        return set()
    if _outside(before, [(h[0], h[1]) for h in hunks]) != _outside(
        after, [(h[2], h[3]) for h in hunks]
    ):
        return set()
    return {h for h in hunks if _touched(before, h[0], h[1]) == _touched(after, h[2], h[3])}


def import_hunks(
    before: list[Token] | None, after: list[Token] | None, hunks: list[Hunk]
) -> set[Hunk]:
    """The hunks that only touch import statements, however many lines those span."""
    if before is None or after is None:
        return set()

    def only(items: list[Token], start: int, count: int) -> bool:
        paths = [t.sig[0] for t in items if _on(t, start, count)]
        return all(p.startswith(_IMPORTS) for p in paths)

    return {h for h in hunks if only(before, h[0], h[1]) and only(after, h[2], h[3])}


def _on(t: Token, start: int, count: int) -> bool:
    return count > 0 and t.start <= start + count - 1 and t.end >= start


def _touched(items: list[Token], start: int, count: int) -> list[tuple[str, str]]:
    return [t.sig for t in items if _on(t, start, count)]


def _outside(items: list[Token], spans: list[tuple[int, int]]) -> list[tuple[str, str]]:
    changed = {at for start, count in spans for at in range(start, start + count)}
    return [t.sig for t in items if changed.isdisjoint(range(t.start, t.end + 1))]
