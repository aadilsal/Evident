"""What a change touched: git hunks mapped onto symbols and map nodes.

Read-only git: `diff` and `show` with external diff tools and textconv drivers off, on top of
the hardened config in `repo._git` (no hooks, no fsmonitor). Never checks anything out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evident.coverage import OTHER_SOURCE
from evident.extract import PARSED_SUFFIXES
from evident.formatting import Hunk, formatting_hunks, tokens
from evident.models import JSON, AnalysisError, Graph, UsageError
from evident.repo import _git

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# Blank, comment and import lines: understood, though they belong to no symbol.
_TRIVIAL = re.compile(
    r"^\s*($|#|//|/\*|\*|import\s|from\s+\S+\s+import\s|export\s.*\sfrom\s"
    r"|(const|let|var)\s+\w+\s*=\s*require\()"
)
_SAFE_DIFF = ["--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "-U0"]
NODE_TYPES = frozenset({"route", "model", "middleware"})


@dataclass
class FileChange:
    path: str  # head path, or the base path when deleted
    status: str  # added | modified | deleted
    removed: list[tuple[int, int]] = field(default_factory=list)  # base side (start, count)
    added: list[tuple[int, int]] = field(default_factory=list)  # head side (start, count)
    hunks: list[Hunk] = field(default_factory=list)  # both sides, paired
    formatting: bool = False  # every hunk leaves the code as it was


@dataclass
class Change:
    files: list[FileChange]
    symbols: list[str]  # changed symbol ids (head)
    nodes: list[str]  # changed route/model/middleware node ids
    removed: list[JSON]  # symbols the change deleted (from the base version)
    added: list[str] = field(default_factory=list)  # changed symbols that are entirely new lines
    hunks: int = 0  # hunks in source files Evident parses
    mapped: int = 0  # of those, hunks that landed on a symbol or node, or that Evident understood
    formatting: int = 0  # of those, hunks that only change formatting or comments
    unmapped: list[str] = field(default_factory=list)  # file:line of module-level changes
    not_analysed: list[str] = field(default_factory=list)  # changed files Evident doesn't parse
    unparsed_source: list[str] = field(default_factory=list)  # changed .go/.java/…: a blind spot
    out_of_scope: list[str] = field(default_factory=list)  # tests, bundles: excluded on purpose


def rev(root: Path, name: str) -> str:
    if name.startswith("-"):
        raise UsageError(f"not a revision: {name}")
    try:
        return _git(["rev-parse", "--verify", f"{name}^{{commit}}"], cwd=root).strip()
    except AnalysisError as exc:
        raise UsageError(f"unknown revision {name!r}") from exc


def file_changes(root: Path, base: str, head: str | None) -> list[FileChange]:
    """Hunks between base and head (or the working tree when head is None)."""
    out = _git(["diff", *_SAFE_DIFF, base, *([head] if head else []), "--", "."], cwd=root)
    files: list[FileChange] = []
    cur: FileChange | None = None
    old_path = new_path = ""
    for line in out.splitlines():
        if line.startswith("diff --git "):
            cur = None
        elif line.startswith("--- "):
            old_path = line[4:].removeprefix("a/")
        elif line.startswith("+++ "):
            new_path = line[4:].removeprefix("b/")
            status = (
                "added"
                if old_path == "/dev/null"
                else "deleted"
                if new_path == "/dev/null"
                else "modified"
            )
            cur = FileChange(old_path if status == "deleted" else new_path, status)
            files.append(cur)
        elif cur is not None and (m := _HUNK.match(line)):
            o_start, o_count = int(m[1]), int(m[2] if m[2] is not None else 1)
            n_start, n_count = int(m[3]), int(m[4] if m[4] is not None else 1)
            if o_count:
                cur.removed.append((o_start, o_count))
            cur.added.append((n_start, n_count))
            cur.hunks.append((o_start, o_count, n_start, n_count))
    return [f for f in files if not f.path.startswith(".evident/")]


def _out_of_scope(path: str) -> bool:
    """Discovery's own exclusions (labelling guide, Scope), for files that no longer exist."""
    from evident.analyze import MAYBE_TEST_DIRS, MINIFIED, SKIP_DIRS, TEST_DIRS, TEST_FILE

    *dirs, name = path.split("/")
    skipped = SKIP_DIRS | TEST_DIRS | MAYBE_TEST_DIRS
    hidden = any(d.startswith(".") for d in dirs)
    return bool(TEST_FILE.search(name) or MINIFIED.search(name) or skipped & set(dirs) or hidden)


def _trivial(path: Path, start: int, count: int) -> bool:
    if not count:
        return False
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    chunk = lines[start - 1 : start - 1 + count]
    return bool(chunk) and all(_TRIVIAL.match(line) for line in chunk)


def _formatting_hunks(root: Path, base: str, f: FileChange) -> set[Hunk]:
    """The hunks of a modified file that leave its code as it was (formatting.py)."""
    if f.status != "modified":
        return set()
    try:
        old = _git(["show", "--no-textconv", f"{base}:{f.path}"], cwd=root)
        new = (root / f.path).read_text(encoding="utf-8", errors="replace")
    except (AnalysisError, OSError):
        return set()
    return formatting_hunks(tokens(f.path, old), tokens(f.path, new), f.hunks)


def _lines(start: int, count: int) -> range:
    """Changed head lines; a pure deletion touches the line it happened after."""
    return range(start, start + count) if count else range(max(start, 1), max(start, 1) + 1)


def _innermost(items: list[JSON], at: int) -> JSON | None:
    hits = [s for s in items if s["line"] <= at <= s["endLine"]]
    return min(hits, key=lambda s: (s["endLine"] - s["line"], -s["line"]), default=None)


def changed(root: Path, graph: Graph, base: str, head: str | None) -> Change:
    files = file_changes(root, base, head)
    by_file: dict[str, list[JSON]] = {}
    for s in graph.symbols or []:
        if s["status"] == "resolved" or s["kind"] == "binding":
            by_file.setdefault(s["file"], []).append(s)
    nodes_by_file: dict[str, list[tuple[str, int, int]]] = {}
    for n in graph.nodes:
        if n.type in NODE_TYPES:
            for ev in n.evidence:
                nodes_by_file.setdefault(ev.file, []).append((n.id, ev.start_line, ev.end_line))
    change = Change(files, [], [], [])
    analysed = {n.id.removeprefix("module:") for n in graph.nodes if n.type == "module"}
    analysed |= {ev.file for n in graph.nodes if n.type == "model" for ev in n.evidence}
    new_lines: dict[str, set[int]] = {}
    for f in files:
        for start, count in f.added:
            new_lines.setdefault(f.path, set()).update(range(start, start + count))
    syms: set[str] = set()
    nodes: set[str] = set()
    for f in files:
        source = f.path.endswith(PARSED_SUFFIXES) and not f.path.endswith(".d.ts")
        if not source:
            change.not_analysed.append(f.path)
            if f.path.lower().endswith(OTHER_SOURCE):
                change.unparsed_source.append(f.path)
            continue
        excluded = (
            _out_of_scope(f.path)
            if f.status == "deleted" or not (root / f.path).exists()
            else f.path not in analysed
        )
        if excluded:
            change.out_of_scope.append(f.path)
            continue
        if f.status == "deleted":
            change.hunks += 1
            continue  # its symbols show up as removed
        cosmetic = _formatting_hunks(root, base, f)
        f.formatting = bool(f.hunks) and len(cosmetic) == len(f.hunks)
        for hunk in f.hunks:
            start, count = hunk[2], hunk[3]
            change.hunks += 1
            if hunk in cosmetic:
                change.formatting += 1
                change.mapped += 1  # understood: nothing to map
                continue
            hit = False
            for at in _lines(start, count):
                sym = _innermost(by_file.get(f.path, []), at)
                if sym is not None:
                    syms.add(sym["id"])
                    hit = True
                for nid, first, last in nodes_by_file.get(f.path, []):
                    if first <= at <= last:
                        nodes.add(nid)
                        hit = True
            if hit or _trivial(root / f.path, start, count):
                change.mapped += 1
            else:
                change.unmapped.append(f"{f.path}:{start}")
    change.symbols = sorted(syms)
    sym_by_id = {x["id"]: x for x in graph.symbols or []}
    change.added = [
        sid
        for sid in change.symbols
        if set(range(sym_by_id[sid]["line"], sym_by_id[sid]["endLine"] + 1))
        <= new_lines.get(sym_by_id[sid]["file"], set())
    ]
    # Every line changed isn't the same as new: an edited one-liner was there before (F-012).
    modified = {f.path for f in files if f.status == "modified"}
    before = {
        path: {d["name"] for d in base_definitions(root, base, path)}
        for path in {sym_by_id[sid]["file"] for sid in change.added} & modified
    }
    change.added = [
        sid
        for sid in change.added
        if sym_by_id[sid]["name"] not in before.get(sym_by_id[sid]["file"], set())
    ]
    change.nodes = sorted(nodes)
    scoped = [f for f in files if f.path not in change.out_of_scope]
    change.removed = removed_symbols(root, base, scoped, graph)
    return change


def base_definitions(root: Path, base: str, path: str) -> list[JSON]:
    """The functions, methods and classes a file defined in the base version (git show,
    read-only, parsed as text)."""
    from evident.syntax import parse
    from evident.universal.js import MODULE
    from evident.universal.js import summarise as summarise_js
    from evident.universal.py import summarise as summarise_py

    if not path.endswith(PARSED_SUFFIXES) or path.endswith(".prisma"):
        return []
    try:
        text = _git(["show", "--no-textconv", f"{base}:{path}"], cwd=root)
    except AnalysisError:
        return []
    tree = parse(path, text)
    if tree is None:
        return []
    summary: Any = (summarise_py if path.endswith(".py") else summarise_js)(tree)[0]
    return [
        {"name": k, "line": v["line"], "endLine": v.get("end", v["line"])}
        for k, v in [*summary.get("scopes", {}).items(), *summary.get("classes", {}).items()]
        if k != MODULE and not re.match(r"^L\d+", k.split(".")[-1])
    ]


def removed_symbols(root: Path, base: str, files: list[FileChange], graph: Graph) -> list[JSON]:
    """Symbols whose definition was deleted: parsed from the base version of each changed file,
    kept when the head no longer has a symbol of that name there."""
    head_names = {(s["file"], s["name"]) for s in graph.symbols or []}
    out: list[JSON] = []
    for f in files:
        if not f.removed:
            continue
        defs = base_definitions(root, base, f.path)
        gone: dict[str, JSON] = {}
        for start, count in f.removed:
            for at in range(start, start + count):
                d = _innermost(defs, at)
                if d is not None and (f.path, d["name"]) not in head_names:
                    gone.setdefault(d["name"], {"file": f.path, **d})
        out += gone.values()
    return sorted(out, key=lambda d: (d["file"], d["line"]))


def dangling_callers(graph: Graph, removed: list[JSON]) -> list[JSON]:
    """Head-side unresolved calls or imports that name a removed symbol: they now point at
    nothing. Matched on the last name segment, within or across files."""
    names = {d["name"].rsplit(".", 1)[-1]: d for d in removed}
    out = []
    for r in graph.relations or []:
        subject = str(r.get("subject", ""))
        last = re.split(r"[.:]", subject)[-1] if subject else ""
        if r["status"] == "unresolved" and last in names:
            out.append({**r, "removedSymbol": names[last]["name"]})
    return out
