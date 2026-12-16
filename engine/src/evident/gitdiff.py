"""What a change touched: git hunks mapped onto symbols and map nodes.

Read-only git: `diff` and `show` with external diff tools and textconv drivers off, on top of
the hardened config in `repo._git` (no hooks, no fsmonitor). Never checks anything out.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evident.coverage import OTHER_SOURCE
from evident.entrypoints import is_inert
from evident.extract import PARSED_SUFFIXES, FileFacts, extract_file
from evident.formatting import Hunk, formatting_hunks, import_hunks, tokens
from evident.impact import MANY_RECEIVERS
from evident.models import JSON, AnalysisError, Graph, Node, RepoInfo, UsageError
from evident.repo import _git

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# Blank, comment and import lines: understood, though they belong to no symbol.
_TRIVIAL = re.compile(
    r"^\s*($|#|//|/\*|\*|import\s|from\s+\S+\s+import\s|export\s.*\sfrom\s"
    r"|(const|let|var)\s+\w+\s*=\s*require\()"
)
_SAFE_DIFF = ["--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "-U0"]
NODE_TYPES = frozenset({"route", "model", "middleware"})
_ANGULAR = "@angular/core"
MIGRATION = re.compile(r"(^|/)(migrations|alembic/versions)/|\.sql$")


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
    fields: dict[str, set[str]] = field(default_factory=dict)  # model -> fields, if only those
    formatting: int = 0  # of those, hunks that only change formatting or comments
    unmapped: list[str] = field(default_factory=list)  # file:line of module-level changes
    not_analysed: list[str] = field(default_factory=list)  # changed files Evident doesn't parse
    unparsed_source: list[str] = field(default_factory=list)  # changed .go/.java/…: a blind spot
    out_of_scope: list[str] = field(default_factory=list)  # tests, bundles: excluded on purpose
    unread: list[str] = field(default_factory=list)  # changed, not read, and it may matter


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


def _is_test(path: str) -> bool:
    from evident.analyze import MAYBE_TEST_DIRS, TEST_DIRS, TEST_FILE

    *dirs, name = path.split("/")
    return bool(TEST_FILE.search(name) or (TEST_DIRS | MAYBE_TEST_DIRS) & set(dirs))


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


def _quiet_hunks(root: Path, base: str, f: FileChange) -> tuple[set[Hunk], set[Hunk]]:
    """The hunks of a modified file that leave its code as it was, and those that only touch
    imports (formatting.py)."""
    if f.status != "modified":
        return set(), set()
    try:
        old = _git(["show", "--no-textconv", f"{base}:{f.path}"], cwd=root)
        new = (root / f.path).read_text(encoding="utf-8", errors="replace")
    except (AnalysisError, OSError):
        return set(), set()
    before, after = tokens(f.path, old), tokens(f.path, new)
    return formatting_hunks(before, after, f.hunks), import_hunks(before, after, f.hunks)


def _rebound(root: Path, base: str, f: FileChange, symbols: list[JSON]) -> set[str]:
    """Functions whose imported name now comes from another module. `from old import f` to
    `from new import f` edits no function, and changes every one that uses f (F-022)."""
    if f.status != "modified":
        return set()
    try:
        old = _summary(f.path, _git(["show", "--no-textconv", f"{base}:{f.path}"], cwd=root))
        new = _summary(f.path, (root / f.path).read_text(encoding="utf-8", errors="replace"))
    except (AnalysisError, OSError):
        return set()
    if old is None or new is None:
        return set()
    was, now = _import_sources(old), _import_sources(new)
    moved = {n for n, source in now.items() if n in was and was[n] != source}
    ids = {s["name"]: s["id"] for s in symbols}
    return {
        ids[scope]
        for scope, info in new.get("scopes", {}).items()
        if scope in ids and moved & set(info.get("reads", {}))
    }


def _import_sources(summary: Any) -> dict[str, tuple[str, str]]:
    """Local name -> (module, imported name). Only the module's last part is compared, so
    writing the same module's path another way isn't a change."""
    out: dict[str, tuple[str, str]] = {}
    for imp in summary.get("imports", []):
        module = re.split(r"[./\\]", re.sub(r"\.[cm]?[jt]sx?$", "", imp["spec"]))[-1]
        pairs = [(str(a), str(b)) for a, b in imp.get("names", [])]
        if imp.get("default"):
            pairs.append(("default", str(imp["default"])))
        for imported, local in pairs:
            out[local] = (module, imported)
    return out


def _summary(path: str, source: str) -> Any:
    from evident.syntax import parse
    from evident.universal.js import summarise as summarise_js
    from evident.universal.py import summarise as summarise_py

    tree = parse(path, source)
    if tree is None:
        return None
    return (summarise_py if path.endswith(".py") else summarise_js)(tree)[0]


def _code_lines(path: Path, start: int, count: int) -> list[int]:
    """The changed head lines that hold code; all of them when none do. The blank line an editor
    adds before a new method belongs to the class around it, but doesn't change the class."""
    lines = list(_lines(start, count))
    code = [at for at in lines if not _trivial(path, at, 1)] if count else []
    return code or lines


_KEY = re.compile(r"""^\s*["']?(\w+)["']?\s*\??\s*[:=]""")


def _model_fields(
    root: Path, base: str, files: list[FileChange], graph: Graph, nodes: list[str]
) -> dict[str, set[str]]:
    """For each changed model where every changed line is a field: which fields. Anything that
    can't be tied to a field (table options, indexes, a base class) leaves the model out, and
    the whole model counts as changed."""
    by_path = {f.path: f for f in files}
    out: dict[str, set[str]] = {}
    for n in graph.nodes:
        if n.id not in nodes or n.type != "model":
            continue
        known = {str(x["name"]) for x in n.attrs.get("fields", [])}
        names: set[str] = set()
        sure = bool(known)
        for ev in n.evidence:
            f = by_path.get(ev.file)
            if f is None:
                continue
            if f.status != "modified":
                sure = False
                continue
            try:
                head = (root / f.path).read_text(encoding="utf-8", errors="replace").splitlines()
                old = _git(["show", "--no-textconv", f"{base}:{f.path}"], cwd=root).splitlines()
            except (AnalysisError, OSError):
                sure = False
                continue
            for o_start, o_count, n_start, n_count in f.hunks:
                if not any(ev.start_line <= at <= ev.end_line for at in _lines(n_start, n_count)):
                    continue
                for text, start, count in ((head, n_start, n_count), (old, o_start, o_count)):
                    for at in range(start, start + count):
                        if at > len(text) or _TRIVIAL.match(text[at - 1]):
                            continue
                        name = _field_at(text, at, known, removed=text is old)
                        if name is None:
                            sure = False
                        else:
                            names.add(name)
        if sure and names:
            out[n.id] = names
    return out


def _field_at(text: list[str], at: int, known: set[str], *, removed: bool) -> str | None:
    """The field a line belongs to: its own key, or the key it's indented under."""
    indent = len(text[at - 1]) - len(text[at - 1].lstrip())
    for i in range(at, max(at - 40, 0), -1):
        line = text[i - 1]
        here = len(line) - len(line.lstrip())
        if not line.strip() or here > indent:
            continue
        m = _KEY.match(line)
        if m and (m[1] in known or (removed and i == at and "(" in line)):
            return m[1]  # a removed `name = Column(...)` is gone from the head's fields
        indent = here
    return None


def mentions(root: Path, graph: Graph) -> Callable[[str, set[str]], bool]:
    """Whether a node's or symbol's source names one of these fields, as a whole word."""
    spans = {n.id: [(e.file, e.start_line, e.end_line) for e in n.evidence] for n in graph.nodes}
    for s in graph.symbols or []:
        spans[s["id"]] = [(s["file"], s["line"], s["endLine"])]
    seen: dict[str, str] = {}

    def check(node: str, names: set[str]) -> bool:
        if node not in seen:
            parts = []
            for file, first, last in spans.get(node, []):
                try:
                    text = (root / file).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                parts += text.splitlines()[first - 1 : last]
            seen[node] = "\n".join(parts)
        return any(re.search(rf"\b{re.escape(n)}\b", seen[node]) for n in names)

    return check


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
            elif not is_inert(f.path) and not _is_test(f.path) and not MIGRATION.search(f.path):
                change.unread.append(f.path)
            continue
        excluded = (
            _out_of_scope(f.path)
            if f.status == "deleted" or not (root / f.path).exists()
            else f.path not in analysed
        )
        if excluded:
            change.out_of_scope.append(f.path)
            if not is_inert(f.path) and not _is_test(f.path):
                change.unread.append(f.path)  # vendored or generated, and shipped all the same
            continue
        if f.status == "deleted":
            change.hunks += 1
            if base_definitions(root, base, f.path):
                change.mapped += 1  # its symbols show up as removed
            else:
                change.unmapped.append(f"{f.path}:1")
            continue
        cosmetic, imports = _quiet_hunks(root, base, f)
        syms |= _rebound(root, base, f, by_file.get(f.path, [])) if f.hunks else set()
        f.formatting = bool(f.hunks) and len(cosmetic) == len(f.hunks)
        for hunk in f.hunks:
            start, count = hunk[2], hunk[3]
            change.hunks += 1
            if hunk in cosmetic:
                change.formatting += 1
                change.mapped += 1  # understood: nothing to map
                continue
            hit = False
            here = by_file.get(f.path, [])
            if not count:  # a pure deletion belongs to what the deleted lines were in
                owners = _owners_of_deleted(root, base, f.path, hunk)
                kept = {x["id"] for x in here if x["name"] in owners}
                syms |= kept
                hit = bool(owners)
                here = [x for x in here if x["endLine"] > start] if not owners else []
            for at in _code_lines(root / f.path, start, count):
                sym = _innermost(here, at)
                if sym is not None:
                    syms.add(sym["id"])
                    hit = True
                for nid, first, last in nodes_by_file.get(f.path, []):
                    if nid.startswith("model:") and sym is not None and sym["kind"] == "method":
                        continue  # a method of the model's class, not its shape
                    if first <= at <= last and (count or at < last or hit):
                        nodes.add(nid)
                        hit = True
            if hit or hunk in imports or _trivial(root / f.path, start, count):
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
        path: {d["name"] for d in base_definitions(root, base, path)} | _base_vars(root, base, path)
        for path in {sym_by_id[sid]["file"] for sid in change.added} & modified
    }
    change.added = [
        sid
        for sid in change.added
        if sym_by_id[sid]["name"] not in before.get(sym_by_id[sid]["file"], set())
    ]
    change.nodes = sorted(nodes)
    change.fields = _model_fields(root, base, files, graph, change.nodes)
    # The class (or table constant) that declares such a model changed in the same limited way.
    for n in graph.nodes:
        for ev in n.evidence if n.id in change.fields else []:
            for s in by_file.get(ev.file, []):
                if (
                    s["id"] in syms
                    and s["kind"] != "method"
                    and (
                        ev.start_line <= s["line"] <= ev.end_line
                        or s["line"] <= ev.start_line <= s["endLine"]
                    )
                ):
                    change.fields[s["id"]] = change.fields[n.id]
    scoped = [f for f in files if f.path not in change.out_of_scope]
    change.removed = removed_symbols(root, base, scoped, graph)
    return change


def base_definitions(root: Path, base: str, path: str) -> list[JSON]:
    """The functions, methods and classes a file defined in the base version (git show,
    read-only, parsed as text)."""
    from evident.universal.js import MODULE

    if not path.endswith(PARSED_SUFFIXES) or path.endswith(".prisma"):
        return []
    try:
        text = _git(["show", "--no-textconv", f"{base}:{path}"], cwd=root)
    except AnalysisError:
        return []
    summary = _summary(path, text)
    if summary is None:
        return []
    shown = {"default", *summary.get("exports", {}), *summary.get("exports", {}).values()}
    return [
        {
            "name": k,
            "line": v.get("from", v["line"]),
            "endLine": v.get("end", v["line"]),
            "exported": path.endswith(".py") or k.split(".")[0] in shown,
        }
        for k, v in [*summary.get("scopes", {}).items(), *summary.get("classes", {}).items()]
        if k != MODULE and not re.match(r"^L\d+", k.split(".")[-1])
    ]


def _base_vars(root: Path, base: str, path: str) -> set[str]:
    """Names of the module-level constants and objects a file had in the base version."""
    try:
        summary = _summary(path, _git(["show", "--no-textconv", f"{base}:{path}"], cwd=root))
    except AnalysisError:
        return set()
    return set((summary or {}).get("vars", {}))


def _owners_of_deleted(root: Path, base: str, path: str, hunk: Hunk) -> set[str]:
    """Names of the functions and classes the deleted lines were part of, in the base version."""
    defs = base_definitions(root, base, path)
    try:
        lines = _git(["show", "--no-textconv", f"{base}:{path}"], cwd=root).splitlines()
    except AnalysisError:
        return set()
    out = set()
    for at in range(hunk[0], hunk[0] + hunk[1]):
        if at <= len(lines) and not _TRIVIAL.match(lines[at - 1]):
            d = _innermost(defs, at)
            if d is None:
                return set()  # module-level code went too: look at where it was
            out.add(str(d["name"]))
    return out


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
        if (
            r["status"] == "unresolved"
            and last in names
            and not r.get("candidates")
            and r.get("reason") != MANY_RECEIVERS  # other classes have the name too
        ):
            out.append({**r, "removedSymbol": names[last]["name"]})
    return out


_USE = re.compile(r"\b\w+\.use\s*\(")


def middleware_uses(root: Path, graph: Graph, changed: list[str]) -> list[JSON]:
    """Changed code handed to middleware in an `app.use(...)` line that no guards edge comes
    from: package middleware (`cors(options)`), so the routes behind it aren't linked."""
    syms = {s["id"]: s for s in graph.symbols or []}
    guarded = {(e.evidence[0].file, e.evidence[0].start_line) for e in graph.edges
               if e.type == "guards" and e.evidence}  # fmt: skip
    # A changed `options.origin` is used wherever `options` is.
    owners = {f"sym:{syms[s]['file']}#{part}": s for s in changed if s in syms
              for part in _prefixes(str(syms[s]["name"]))}  # fmt: skip
    texts: dict[str, list[str]] = {}
    out: dict[tuple[str, int], JSON] = {}
    for r in graph.relations or []:
        if r["status"] != "resolved" or r["type"] not in ("references", "reads", "calls"):
            continue
        sid = owners.get(str(r.get("to")))
        for e in r["evidence"] if sid else []:
            at = (e["file"], e["startLine"])
            if at in guarded or at in out:
                continue
            if e["file"] not in texts:
                try:
                    texts[e["file"]] = (root / e["file"]).read_text("utf-8", "replace").splitlines()
                except OSError:
                    texts[e["file"]] = []
            lines = texts[e["file"]]
            if 0 < at[1] <= len(lines) and _USE.search(lines[at[1] - 1]):
                out[at] = {"symbol": sid, "file": at[0], "line": at[1]}
    return sorted(out.values(), key=lambda m: (m["file"], m["line"]))


def angular_imports(graph: Graph, reached: list[str], facts: dict[str, FileFacts]) -> list[str]:
    """Where the reached code's files import `@angular/core`. Angular templates (`templateUrl`
    files and inline `template` strings) use such code, and Evident doesn't read them."""
    files = {s["file"] for s in graph.symbols or [] if s["id"] in set(reached)}
    out = []
    for file in sorted(files & facts.keys()):
        imports = facts[file].raw.get("js", {}).get("imports", [])
        lines = [i["line"] for i in imports if i["spec"] == _ANGULAR]
        out += [f"{file}:{n}" for n in lines[:1]]
    return out


def _prefixes(name: str) -> list[str]:
    """`a.b.c` -> a, a.b, a.b.c"""
    parts = name.split(".")
    return [".".join(parts[: i + 1]) for i in range(len(parts))]


# Text that may register a route: without it on the base side, no route can have been removed.
_ROUTE_TEXT = re.compile(
    r"""(?ix)\.\s*(get|post|put|patch|delete|head|options|all|route|register|use|add_api_route
    |add_url_rule|include_router|register_blueprint)\s*\( | @\w*(Get|Post|Put|Patch|Delete|All
    |Controller|route|action)\b | urlpatterns | \b(re_)?path\s*\(
    | export\b.*\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b"""
)
_ROUTE_FILE = re.compile(r"(^|/)(page|route|layout)\.[cm]?[jt]sx?$")


def removed_routes(
    root: Path, base: str, change: Change, graph: Graph, facts: dict[str, FileFacts]
) -> list[Node]:
    """Routes the base version served and the head doesn't, with their base evidence.

    The base graph is built from text: the head's facts, with each changed file read again from
    `git show`. Nothing is checked out or run."""
    changed_files = [f for f in change.files if f.path.endswith(PARSED_SUFFIXES) or f.path in facts]
    before = dict(facts)
    routes = False
    for f in changed_files:
        before.pop(f.path, None)
        if f.status == "added" or f.path in change.out_of_scope:
            continue
        try:
            text = _git(["show", "--no-textconv", f"{base}:{f.path}"], cwd=root)
        except AnalysisError:
            continue
        before[f.path] = extract_file(f.path, text, base)
        if f.removed and (_ROUTE_FILE.search(f.path) or _ROUTE_TEXT.search(text)):
            routes = True
    if not routes:
        return []
    from evident.pipeline import link

    old = link(before, RepoInfo("local", root.name, base, ""))
    still = {_route_shape(n) for n in graph.nodes if n.type == "route"}
    return [n for n in old.nodes if n.type == "route" and _route_shape(n) not in still]


def _route_shape(n: Node) -> str:
    """Renaming a path parameter (`:id` to `:userId`) doesn't remove the route."""
    return re.sub(r"/:\w+", "/:x", n.id)
