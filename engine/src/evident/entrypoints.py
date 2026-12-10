"""How a repository is run, and what it offers to code outside it.

A dependency graph can't show two kinds of dependents: whoever runs a command, and whoever
installs the package. Both are written down in manifests, so they are read from there (as text;
nothing is executed). Impact uses them to name where a chain ends, instead of taking "nobody in
this repository uses it" for "nobody uses it" (docs/risk-rules.md, A LOW must be earned).
"""

from __future__ import annotations

import configparser
import json
import os
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any

from evident.models import JSON

MAX_MANIFEST = 1 << 20
_SKIP = frozenset(
    {"node_modules", "dist", "build", "vendor", "venv", "site-packages", "__pycache__", "target",
     "examples", "example", "fixtures", "templates"}
)  # fmt: skip
_JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
_FILE = re.compile(
    r"(?<![\w/@])(?:\./)?([\w@.-]+(?:/[\w@.()\[\]-]+)*\.(?:py|[cm]?[jt]sx?))(?![\w/])"
)
_MODULE = re.compile(r"(?:uvicorn|gunicorn|hypercorn|celery|flask|daphne)\b[^&|;]*?\s([\w.]+):\w+")
_DASH_M = re.compile(r"python[\d.]*\s+-m\s+([\w.]+)")
_LAUNCH_FILE = re.compile(
    r"(^|/)(dockerfile[^/]*|[^/]*\.dockerfile|procfile|(docker-)?compose[^/]*\.ya?ml|[^/]*\.service|"
    r"fly\.toml|render\.yaml|app\.json|ecosystem\.config\.[cm]?js|supervisord\.conf)$",
    re.IGNORECASE,
)
# Changed files that can't change what runs: prose, images, editor and repository housekeeping.
_INERT = re.compile(
    r"(^|/)(license|licence|notice|authors|codeowners|\.gitignore|\.gitattributes|\.editorconfig|"
    r"\.prettierrc[^/]*|\.prettierignore|\.eslintrc[^/]*|\.eslintignore|\.all-contributorsrc|"
    r"\.mailmap|\.nvmrc|\.env\.(example|sample|template))$"
    r"|\.(md|mdx|rst|adoc|png|jpe?g|gif|svg|ico|webp|avif|pdf|woff2?|ttf|otf|mp4|d\.ts)$"
    r"|(^|/)(docs?|\.github|\.vscode|\.idea|\.husky|\.devcontainer)/",
    re.IGNORECASE,
)


def is_launch_file(path: str) -> bool:
    return bool(_LAUNCH_FILE.search(path))


def is_inert(path: str) -> bool:
    """A change here is read as "no effect on what runs" without looking inside."""
    return bool(_INERT.search(path))


def read(root: Path) -> list[JSON]:
    """Commands and published packages, each with the manifest line that declares it."""
    out: list[JSON] = []
    files: set[str] = set()
    manifests: list[str] = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(
            d for d in dirs if d.lower() not in _SKIP and (not d.startswith(".") or d == ".docker")
        )
        here = Path(folder).relative_to(root).as_posix()
        prefix = "" if here == "." else f"{here}/"
        for name in sorted(names):
            rel = prefix + name
            files.add(rel)
            if name in ("package.json", "pyproject.toml", "setup.py", "setup.cfg") or (
                is_launch_file(rel)
            ):
                manifests.append(rel)
    for rel in manifests:
        path = root / rel
        try:
            if path.is_symlink() or path.stat().st_size > MAX_MANIFEST:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name = rel.rsplit("/", 1)[-1]
        base = rel[: -len(name)]
        try:
            if name == "package.json":
                out += _package_json(rel, base, text, files)
            elif name == "pyproject.toml":
                out += _pyproject(rel, base, text, files)
            elif name in ("setup.py", "setup.cfg"):
                out += _setup(rel, base, text, files)
            else:
                out += _launch(rel, base, text, files)
        except (ValueError, TypeError, AttributeError, tomllib.TOMLDecodeError, configparser.Error):
            continue  # a malformed manifest declares nothing Evident can read
    seen: set[tuple[str, str, str]] = set()
    kept = []
    for e in out:
        key = (e["kind"], e["name"], e["file"])
        if key not in seen:
            seen.add(key)
            kept.append(e)
    return kept


def _line(text: str, needle: str) -> int:
    i = text.find(needle)
    return text.count("\n", 0, i) + 1 if i >= 0 else 1


def _entry(kind: str, name: str, file: str, manifest: str, line: int, **more: Any) -> JSON:
    return {
        "kind": kind,
        "name": name[:200],
        "file": file,
        "manifest": manifest,
        "line": line,
    } | more


def _find(base: str, target: str, files: set[str]) -> str | None:
    """The source file a manifest path means: itself, or the source a build output comes from."""
    path = PurePosixPath(base + target.removeprefix("./"))
    plain = str(path)
    if plain in files:
        return plain
    stem = re.sub(r"\.(d\.ts|[cm]?[jt]sx?)$", "", path.name)
    inner = [p for p in path.parts[len(PurePosixPath(base).parts) : -1]]
    for skip in range(len(inner) + 1):  # lib/cjs/Trans.js -> Trans, then src/Trans
        tail = "/".join([*inner[skip:], stem])
        for lead in ("src/", "", "lib/", "source/"):
            for suffix in ("", "/index"):
                for ext in _JS:
                    if (hit := f"{base}{lead}{tail}{suffix}{ext}") in files:
                        return hit
    return None


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    return [s for v in value for s in _strings(v)] if isinstance(value, list) else []


def _package_json(rel: str, base: str, text: str, files: set[str]) -> list[JSON]:
    data = json.loads(text)
    name = data.get("name") or (base.rstrip("/") or "package")
    out: list[JSON] = []
    raw_bin = data.get("bin")
    bins = {name.split("/")[-1]: raw_bin} if isinstance(raw_bin, str) else raw_bin or {}
    for cmd, target in bins.items():
        if hit := _find(base, str(target), files):
            out.append(_entry("command", str(cmd), hit, rel, _line(text, f'"{target}"')))
    for script, cmd in (data.get("scripts") or {}).items():
        if isinstance(cmd, str) and not re.match(r"(pre|post)?(test|lint|format)", script):
            for hit in _files_in(cmd, base, files):
                out.append(
                    _entry("command", f"npm run {script}", hit, rel, _line(text, f'"{script}"'))
                )
    surface = [data.get(k) for k in ("exports", "main", "module", "browser")]
    published = any(surface) or data.get("types") or data.get("files") or data.get("publishConfig")
    if published and not data.get("private") and data.get("name"):
        entries = sorted({h for s in _strings(surface) if (h := _find(base, s, files))})
        if any("*" in s for s in _strings(surface)):
            entries = []  # `"./*"`: any file may be imported
        line = _line(text, '"name"')
        out.append(_entry("package", name, rel, rel, line, dir=base.rstrip("/"), entries=entries))
    return out


def _files_in(cmd: str, base: str, files: set[str]) -> list[str]:
    hits = [h for m in _FILE.finditer(cmd) if (h := _find(base, m[1], files))]
    for m in [*_MODULE.finditer(cmd), *_DASH_M.finditer(cmd)]:
        hits += _module_file(m[1], base, files)
    return list(dict.fromkeys(hits))


def _module_file(module: str, base: str, files: set[str]) -> list[str]:
    tail = module.replace(".", "/")
    for lead in (base, f"{base}src/", ""):
        for end in (".py", "/__main__.py", "/__init__.py"):
            if f"{lead}{tail}{end}" in files:
                return [f"{lead}{tail}{end}"]
    return []


def _pyproject(rel: str, base: str, text: str, files: set[str]) -> list[JSON]:
    data = tomllib.loads(text)
    project = data.get("project") or {}
    poetry = (data.get("tool") or {}).get("poetry") or {}
    scripts = {**(project.get("scripts") or {}), **(poetry.get("scripts") or {})}
    out = [
        _entry(
            "command",
            str(cmd),
            hit,
            rel,
            _line(text, str(target)),
            symbol=str(target).partition(":")[2],
        )
        for cmd, target in scripts.items()
        if isinstance(target, str)
        for hit in _module_file(target.partition(":")[0], base, files)
    ]
    name = project.get("name") or poetry.get("name")
    if name and data.get("build-system") and poetry.get("package-mode") is not False:
        out += _python_package(str(name), rel, base, _line(text, "name"), files)
    return out


def _python_package(name: str, rel: str, base: str, line: int, files: set[str]) -> list[JSON]:
    folder = re.sub(r"[-.]+", "_", name).lower()
    for lead in (base, f"{base}src/"):
        if f"{lead}{folder}/__init__.py" in files or f"{lead}{folder}.py" in files:
            return [_entry("package", name, rel, rel, line, dir=f"{lead}{folder}", entries=[])]
    return []


def _setup(rel: str, base: str, text: str, files: set[str]) -> list[JSON]:
    out = [
        _entry("command", m[1], hit, rel, _line(text, m[0]), symbol=m[3])
        for m in re.finditer(r"([\w-]+)\s*=\s*([\w.]+):(\w+)", text)
        for hit in _module_file(m[2], base, files)
    ]
    m = re.search(r"""(?m)^\s*name\s*=\s*["']?([\w.-]+)""", text)
    return out + (_python_package(m[1], rel, base, _line(text, m[0]), files) if m else [])


def _launch(rel: str, base: str, text: str, files: set[str]) -> list[JSON]:
    out = []
    for i, row in enumerate(text.splitlines(), 1):
        if not re.search(r"(?i)\b(cmd|entrypoint|command|execstart|script)\b|^\s*-?\s*\w+:\s", row):
            continue
        plain = re.sub(r"""[\[\]"',]""", " ", row)
        for hit in _files_in(plain, base, files) or _files_in(plain, "", files):
            out.append(_entry("command", rel.rsplit("/", 1)[-1], hit, rel, i))
    return out


def drop_applications(entries: list[JSON], route_files: set[str]) -> list[JSON]:
    """A folder that serves routes is an application, whatever its manifest could publish."""

    def serves(folder: str) -> bool:
        return any(
            (not folder or f.startswith(folder + "/"))
            and _SKIP.isdisjoint(f.removeprefix(folder).lower().split("/")[:-1])
            for f in route_files
        )

    return [e for e in entries if e["kind"] != "package" or not serves(e["dir"])]


def public_symbols(entries: list[JSON], exported: dict[str, dict[str, str]]) -> dict[str, str]:
    """Symbol id -> the package that offers it. `exported` maps each file to what it exports
    ({exported name: symbol id}), re-exports followed."""
    out: dict[str, str] = {}
    packages = [e for e in entries if e["kind"] == "package"]
    for p in sorted(packages, key=lambda e: len(e["dir"])):  # the innermost package wins
        folder = p["dir"]
        for file, names in exported.items():
            inside = not folder or file.startswith(folder + "/") or file == folder + ".py"
            if not inside or (p["entries"] and file not in p["entries"]):
                continue
            if file.endswith(".py") and re.search(r"(^|/)_(?!_init__)", file[len(folder) :]):
                continue  # dynaconf/_internal.py says so itself
            for name, sid in names.items():
                if not name.startswith("_"):
                    out[sid] = p["name"]
    return out
