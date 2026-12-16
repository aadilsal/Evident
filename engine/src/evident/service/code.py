"""The lines of code a PR comment quotes: where the change is used, and what a constant was
before. The checkout is untrusted, so files are only read as text, and only from inside it."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evident.repo import _SAFE_GIT

JSON = dict[str, Any]
MAX_FILE = 2 * 1024 * 1024
TIMEOUT_S = 30
WIDTH = 80
LONG = 400  # kept to see what a line does; a comment shows WIDTH of it
# Values that shouldn't be repeated in a comment, whatever the repository did with them.
SECRET = re.compile(r"(?i)secret|token|passw|credential|api_?key|private_?key|auth_?key|salt")
_LITERAL = re.compile(r"""(["'`])(?=[^"'`\s]*\d)(?=[^"'`\s]*[A-Za-z])[A-Za-z0-9+/=_.\-]{20,}\1""")
_LOGIN = re.compile(r"://[^/\s:@\"']+:[^@\s\"']+@")
_HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ASSIGNED = re.compile(r"""(?P<key>[\w-]+)["']?\]?\s*[:=]\s*(?P<q>["'`])[^"'`]+(?P=q)""")


@dataclass(frozen=True)
class Code:
    lines: dict[str, str] = field(default_factory=dict)  # "file:line" -> that line
    # A changed constant's id -> its value before (None: it wasn't there) and now
    values: dict[str, tuple[str | None, str]] = field(default_factory=dict)
    existed: frozenset[str] = frozenset()  # constants the base version has too
    files: frozenset[str] = frozenset()  # every file the PR changes
    # The lines GitHub shows in the diff: each change with three lines around it
    visible: dict[str, tuple[tuple[int, int], ...]] = field(default_factory=dict)

    def shows(self, ref: str) -> bool:
        """Whether the first line of "file:line" or "file:from-to" is in the diff as shown."""
        file, _, at = ref.rpartition(":")
        line = int(at.split("-")[0]) if at.split("-")[0].isdigit() else 0
        return any(a <= line <= b for a, b in self.visible.get(file, ()))


def _git(root: Path, *args: str) -> str:
    try:
        out = subprocess.run(
            [*_SAFE_GIT, *args], cwd=root, capture_output=True, timeout=TIMEOUT_S, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.decode("utf-8", "replace")


def _read(root: Path, name: str) -> list[str]:
    """A link in the repository could point at a file of the server's, so it's never followed."""
    path = root / name
    try:
        inside = path.resolve().is_relative_to(root.resolve())
        if not inside or path.is_symlink() or path.stat().st_size > MAX_FILE:
            return []
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        return []


def masked(line: str) -> str:
    """The line without what looks like a secret in it."""
    line = _LITERAL.sub('"…"', _LOGIN.sub("://…@", line))
    return _ASSIGNED.sub(
        lambda m: m[0][: m.start("q") - m.start()] + '"…"' if SECRET.search(m["key"]) else m[0],
        line,
    )


def quoted(lines: list[str], at: int) -> str:
    """Line `at`, joined with the next ones while it only opens a bracket."""
    text = lines[at - 1].strip() if 0 < at <= len(lines) else ""
    for more in lines[at : at + 3]:
        if not text.endswith(("(", "[", "{")):
            break
        text += more.strip()
    return " ".join(masked(text).split())[:LONG]


def clip(text: str, name: str = "") -> str:
    """The text cut to fit a comment, with `name` still in it."""
    if len(text) <= WIDTH:
        return text
    at = text.find(name) if name else 0
    if at + len(name) < WIDTH - 1:
        return text[: WIDTH - 1].rstrip() + "…"
    start = max(0, at - WIDTH // 2)
    end = start + WIDTH - 2
    return "…" + text[start:end].strip() + ("…" if end < len(text) else "")


def _value(text: str, name: str) -> tuple[bool, str | None]:
    """Whether `name` is assigned at the top level of `text`, and the value if it's one line."""
    found = re.findall(
        rf"(?m)^(?:export\s+)?(?:(?:const|let|var)\s+)?{re.escape(name)}\s*(?::[^=\n]+)?=(?!=)(.*)$",
        text,
    )
    if len(found) != 1:
        return bool(found), None
    value = re.sub(r"\s+(#|//)[^\"'`]*$", "", found[0].strip()).rstrip(";").strip()
    if not value or len(value) > WIDTH // 2 or value.endswith(("(", "[", "{", "\\", ",")):
        return True, None
    return True, value


def _visible(diff: str) -> dict[str, tuple[tuple[int, int], ...]]:
    """The head's lines in a unified diff. A line's content can look like a header, so the
    lines each hunk announces are skipped."""
    out: dict[str, list[tuple[int, int]]] = {}
    file, old, new = "", 0, 0
    for line in diff.split("\n"):
        if old > 0 or new > 0:
            old -= line[:1] in ("-", " ")
            new -= line[:1] in ("+", " ")
        elif line.startswith("+++ "):
            file = line[6:].rstrip("\t") if line.startswith("+++ b/") else ""
        elif found := _HUNK.match(line):
            old, new = (int(n) if n is not None else 1 for n in (found[1], found[3]))
            if file and new:
                out.setdefault(file, []).append((int(found[2]), int(found[2]) + new - 1))
    return {f: tuple(spans) for f, spans in out.items()}


def read(root: Path, base: str, diff: JSON) -> Code:
    rows: list[JSON] = diff.get("results", [])
    texts: dict[str, list[str]] = {}
    lines: dict[str, str] = {}
    for x in rows:
        dangling = (x.get("attrs") or {}).get("rule") == "dangling-reference"
        route = x.get("type") == "changed" and str(x["id"]).startswith("route:")
        if x.get("type") not in ("affected", "route") and not dangling and not route:
            continue
        for ref in x.get("evidence") or []:
            file, _, at = str(ref).rpartition(":")
            if ref in lines or not at.split("-")[0].isdigit():
                continue
            if file not in texts:
                texts[file] = _read(root, file)
            if text := quoted(texts[file], int(at.split("-")[0])):
                lines[ref] = text
    before: dict[str, str] = {}
    values: dict[str, tuple[str | None, str]] = {}
    existed = set()
    for x in rows:
        if x.get("type") != "changed" or not str(x.get("message", "")).startswith("binding "):
            continue
        file, _, name = str(x["id"])[4:].partition("#")
        if file not in before:
            before[file] = _git(root, "show", "--no-textconv", f"{base}:{file}")
        there, old = _value(before[file], name)
        _, new = _value("\n".join(_read(root, file)), name)
        if there:
            existed.add(x["id"])
        if new is not None and (old is not None or not there) and not SECRET.search(name):
            values[x["id"]] = (masked(old) if old else None, masked(new))
    names = _git(root, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, "HEAD")
    shown = _git(
        root,
        *("-c", "core.quotePath=false", "diff", "--no-ext-diff", "--no-textconv", "--no-color"),
        *("--find-renames", "-U3", "--inter-hunk-context=0", "--src-prefix=a/", "--dst-prefix=b/"),
        *(base, "HEAD"),
    )
    return Code(
        lines,
        values,
        frozenset(existed),
        frozenset(n for n in names.split("\0") if n),
        _visible(shown),
    )
