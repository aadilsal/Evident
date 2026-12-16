"""Build or incrementally refresh the graph for a local folder or a GitHub repo."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from evident import cache, entrypoints
from evident.coverage import Inventory, is_other_source
from evident.coverage import summary as coverage_summary
from evident.extract import FileFacts, extract_file, is_parsed
from evident.group import GroupSource, LLMClient, assign_groups, client_from_env, has_llm_groups
from evident.health import run_health
from evident.models import AnalysisError, Graph, RepoInfo
from evident.pipeline import link
from evident.repo import (
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_REPO_BYTES,
    GitHubRepo,
    check_size,
    local_dirty,
    local_head,
    looks_like_url,
    parse_github,
    remote_head,
    shallow_clone,
)

SKIP_DIRS = frozenset(
    {"node_modules", "dist", "build", "out", "coverage", "vendor", "__pycache__", "generated"}
)
CacheState = Literal["hit", "partial", "miss"]
# Progress hook: (stage, counts). Stages: fetch, parse, extract, link, analyse, group, done.
Progress = Callable[[str, dict[str, int]], None]


def _quiet(stage: str, counts: dict[str, int]) -> None:
    del stage, counts


@dataclass
class AnalyzeResult:
    graph: Graph
    cache_dir: Path
    files: int
    parsed: int
    reused: int
    cache_state: CacheState
    llm: Literal["used", "skipped", "unavailable"]
    duration_ms: int

    def stats(self) -> dict[str, Any]:
        by_type: dict[str, int] = {}
        for n in self.graph.nodes:
            by_type[n.type] = by_type.get(n.type, 0) + 1
        try:
            graph_path = os.path.relpath(self.cache_dir / "graph.json")
        except ValueError:  # different drive on Windows
            graph_path = str(self.cache_dir / "graph.json")
        return {
            "files": self.files,
            "parsed": self.parsed,
            "reused": self.reused,
            "nodes": len(self.graph.nodes),
            "edges": len(self.graph.edges),
            "findings": len(self.graph.findings),
            "byType": by_type,
            "durationMs": self.duration_ms,
            "cache": self.cache_state,
            "llm": self.llm,
            "graphPath": graph_path.replace("\\", "/"),
            **({"stack": self.graph.stack} if self.graph.stack is not None else {}),
            **(
                {"coverage": coverage_summary(self.graph.coverage)}
                if self.graph.coverage is not None
                else {}
            ),
        }


def _sha1(data: bytes) -> str:
    return hashlib.sha1(data, usedforsecurity=False).hexdigest()


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# Vendored bundles (bootstrap.min.js): not first-party source (architecture.md, Parse stage).
MINIFIED = re.compile(r"\.min\.[cm]?js$")
TEST_FILE = re.compile(
    r"(?i)(\.(test|spec|e2e|e2e-spec|stories|cy)\.[cm]?[jt]sx?$|^test_[^/]*\.py$|_test\.py$"
    r"|^conftest\.py$|^tests\.py$)"
)
# Always test code, wherever they are.
TEST_DIRS = frozenset({"__tests__", "__mocks__"})
# Test code at a package root, or when the folder holds test files; otherwise maybe a feature
# (an exam app has `app/tests/page.tsx`).
MAYBE_TEST_DIRS = frozenset({"test", "tests", "e2e", "cypress", "spec"})
PACKAGE_FILES = frozenset(
    {"package.json", "pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "manage.py"}
)
# A folder with one of these serves routes or models, so it's the app itself.
APP_FILE = re.compile(r"^((page|route|layout)\.[cm]?[jt]sx?|urls\.py|apps\.py)$")
DOT_DIRS = frozenset({".well-known"})  # a URL segment, not a hidden folder


def _is_test_dir(path: Path, siblings: list[str]) -> bool:
    if path.name in TEST_DIRS:
        return True
    if path.name not in MAYBE_TEST_DIRS:
        return False
    try:
        inside = [p.name for p in path.iterdir()]
    except OSError:
        return False
    if any(APP_FILE.match(n) for n in inside):
        return False
    return not PACKAGE_FILES.isdisjoint(siblings) or any(TEST_FILE.search(n) for n in inside)


def discover(
    root: Path, inventory: Inventory | None = None
) -> list[tuple[str, Path, os.stat_result]]:
    """Analysable first-party files under root (docs/labelling-guide.md, Scope). Never follows
    symlinks; skips dot-dirs, build output and tests. Source files in languages Evident doesn't
    parse go into `inventory` so coverage can report them."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if (d in DOT_DIRS or not d.startswith("."))
            and d not in SKIP_DIRS
            and not _is_test_dir(Path(dirpath) / d, filenames)
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or TEST_FILE.search(name) or MINIFIED.search(name):
                continue
            if not is_parsed(rel):
                if inventory is not None and is_other_source(rel):
                    inventory.skipped[rel] = "unsupported-language"
                continue
            found.append((rel, path, path.stat()))
            if len(found) > MAX_FILES:
                raise AnalysisError(
                    f"this repository has more than {MAX_FILES:,} source files, "
                    "the most Evident can analyse today"
                )
    return found


def analyze(
    target: str = ".",
    *,
    use_llm: bool = True,
    cache_root: Path | None = None,
    llm: LLMClient | None = None,
    progress: Progress | None = None,
) -> AnalyzeResult:
    """Analyse a local folder (cache in <folder>/.evident) or a GitHub URL (cache in ./.evident).

    With use_llm, the client defaults to Groq when GROQ_API_KEY is set in the environment.
    """
    started = time.perf_counter()
    report = progress or _quiet
    client = (llm or client_from_env()) if use_llm else None
    gh = parse_github(target)
    if gh is not None:
        result = _analyze_github(
            gh, use_llm=use_llm, cache_root=cache_root or Path.cwd(), llm=client, report=report
        )
    elif looks_like_url(target):
        raise AnalysisError(f"only https://github.com/<owner>/<repo> URLs are supported: {target}")
    else:
        root = Path(target).resolve()
        if not root.is_dir():
            raise AnalysisError(f"not a directory: {target}")
        result = _analyze_dir(
            root,
            cache_dir=root / cache.CACHE_DIR,
            repo_name=root.name,
            sha=local_head(root),
            host="local",
            dirty=local_dirty(root),
            use_llm=use_llm,
            llm=client,
            report=report,
        )
    result.duration_ms = int((time.perf_counter() - started) * 1000)
    report("done", {"nodes": len(result.graph.nodes), "edges": len(result.graph.edges)})
    return result


def _analyze_github(
    gh: GitHubRepo, *, use_llm: bool, cache_root: Path, llm: LLMClient | None, report: Progress
) -> AnalyzeResult:
    cache_dir = cache_root / cache.CACHE_DIR / "github" / gh.owner / gh.name
    report("fetch", {})
    sha = remote_head(gh)
    cached = cache.load_graph(cache_dir)
    if cached is not None and cached.repo.sha == sha:
        n = len(cache.load_manifest(cache_dir) or {})
        return AnalyzeResult(cached, cache_dir, n, 0, n, "hit", "skipped", 0)
    check_size(gh)
    tmp = Path(tempfile.mkdtemp(prefix="evident-"))
    try:
        checkout = tmp / "repo"
        shallow_clone(gh, checkout)
        return _analyze_dir(
            checkout,
            cache_dir=cache_dir,
            repo_name=gh.name,
            sha=local_head(checkout) or sha,
            host="github.com",
            owner=gh.owner,
            ref=gh.ref,
            use_llm=use_llm,
            llm=llm,
            report=report,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _analyze_dir(
    root: Path,
    *,
    cache_dir: Path,
    repo_name: str,
    sha: str | None,
    host: Literal["github.com", "local"],
    owner: str | None = None,
    ref: str | None = None,
    dirty: bool | None = None,
    use_llm: bool,
    llm: LLMClient | None = None,
    report: Progress = _quiet,
) -> AnalyzeResult:
    inventory = Inventory()
    files = discover(root, inventory)
    report("parse", {"files": len(files)})
    if sum(st.st_size for _, _, st in files) > MAX_REPO_BYTES:
        raise AnalysisError(
            f"this repository has more than {MAX_REPO_BYTES >> 20} MB of source files, "
            "the most Evident can analyse today"
        )
    previous = cache.load_manifest(cache_dir)
    entries: dict[str, cache.FileEntry] = {}
    fresh: set[str] = set()
    for rel, path, st in files:
        if st.st_size > MAX_FILE_BYTES:
            inventory.skipped[rel] = "too-large"  # minified or generated; not worth parsing
            continue
        old = (previous or {}).get(rel)
        if old and old.size == st.st_size and old.mtime_ns == st.st_mtime_ns:
            entries[rel] = old
            continue
        data = path.read_bytes()
        digest = _sha1(data)
        if old and old.hash == digest:
            entries[rel] = cache.FileEntry(st.st_size, st.st_mtime_ns, digest, old.facts)
            continue
        fresh.add(rel)
        entries[rel] = cache.FileEntry(st.st_size, st.st_mtime_ns, digest, FileFacts())

    inventory.entry_points = entrypoints.read(root)
    state_of = [f"{p}\0{e.hash}" for p, e in sorted(entries.items())]
    state_of.append(json.dumps(inventory.entry_points, sort_keys=True))
    worktree_hash = _sha1("\n".join(state_of).encode())
    sha = sha or worktree_hash
    unchanged = previous is not None and not fresh and set(previous) == set(entries)
    state: CacheState = "miss" if previous is None else "hit" if unchanged else "partial"

    cached_graph = cache.load_graph(cache_dir) if unchanged else None
    if (
        cached_graph is not None
        and cached_graph.repo.sha == sha
        and cached_graph.repo.worktree_hash == worktree_hash
    ):
        llm_state: GroupSource = "skipped"
        # A --no-llm run caches directory groups; regroup (no re-parse) when the LLM is now wanted.
        if use_llm and llm is not None and not has_llm_groups(cached_graph):
            report("group", {})
            llm_state = assign_groups(cached_graph, llm, use_llm=True)
            if llm_state == "used":
                cache.save(cache_dir, entries, cached_graph)
        return AnalyzeResult(
            cached_graph, cache_dir, len(entries), 0, len(entries), "hit", llm_state, 0
        )

    report("extract", {"files": len(entries), "parsed": len(fresh)})
    for rel in fresh:
        text = (root / rel).read_bytes().decode("utf-8", errors="replace")
        entries[rel].facts = extract_file(rel, text, sha)

    repo = RepoInfo(host, repo_name, sha, _now(), owner, ref, dirty, worktree_hash)
    graph = link({rel: e.facts for rel, e in entries.items()}, repo, inventory)
    routes = sum(1 for n in graph.nodes if n.type == "route")
    report("link", {"nodes": len(graph.nodes), "edges": len(graph.edges), "routes": routes})
    graph.findings = run_health(graph)
    report("analyse", {"findings": len(graph.findings)})
    llm_state = assign_groups(graph, llm, use_llm=use_llm)
    report("group", {"groups": len(graph.groups)})
    problems = graph.check_integrity()
    if problems:
        raise AnalysisError("engine produced an invalid graph: " + "; ".join(problems[:5]))
    cache.save(cache_dir, entries, graph)
    return AnalyzeResult(
        graph, cache_dir, len(entries), len(fresh), len(entries) - len(fresh), state, llm_state, 0
    )
