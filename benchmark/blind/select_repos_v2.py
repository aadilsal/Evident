"""Choose blind cohort 2 by the rule in benchmark/repository-selection-v2.md.

Reuses version 1's search, PR rules and random order. Text search and git metadata only:
Evident's analysis never runs, and repo code never does. Prints names and counts, no PR titles.
Usage (from engine/): uv run python ../benchmark/blind/select_repos_v2.py
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from evident.models import AnalysisError
from evident.prbench import checkout, history_clone
from evident.repo import _git

# Loaded under its own name: the structure benchmark has a select_repos.py too, which it imports.
_spec = importlib.util.spec_from_file_location(
    "selection_v1", Path(__file__).resolve().parent / "select_repos.py"
)
if _spec is None or _spec.loader is None:
    raise SystemExit("select_repos.py not found")
v1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v1)

COHORT = 2
POLICY = "benchmark/repository-selection-v2.md"
v1.PRS_PER_REPO = 5
PER_SIZE = 6
MIN_COMPONENTS = 30
LIBRARY_FILES = 15
JS, PY = ("TypeScript", "JavaScript"), ("Python",)
EXAMPLES = re.compile(r"(?i)(^|/)(examples?|demos?|docs?|playground|samples?|website|www)/")
COMPONENT = re.compile(r"\.[jt]sx$")
MOUNTS = re.compile(r"\bcreateRoot\(|\bReactDOM\.render\(|\bhydrateRoot\(")
BUILD_SYSTEM = re.compile(r"(?m)^\[build-system\]")
# slot: (group, topic, languages)
SLOTS: list[tuple[str, str, str, tuple[str, ...]]] = [
    *(
        (f, "application", topic, languages)
        for f, (topic, languages, *_) in v1.held_out.FRAMEWORKS.items()
    ),
    ("nextjs", "application", "nextjs", JS),
    ("nextjs", "application", "nextjs", JS),
    *[("react", "application", "react", JS)] * 3,
    ("library", "library", "react-component", JS),
    ("library", "library", "npm-package", JS),
    ("library", "library", "python-library", PY),
    ("library", "library", "pypi", PY),
]


def seed() -> str:
    dirty = _git(["status", "--porcelain", "--", POLICY, "benchmark/blind"], cwd=v1.ROOT).strip()
    added = _git(["log", "--diff-filter=A", "--format=%H", "--", POLICY], cwd=v1.ROOT).split()
    if dirty or not added:
        raise SystemExit(f"commit {POLICY} and this script first")
    return added[-1]


def publishes(manifests: dict[str, str]) -> bool:
    for path, text in manifests.items():
        if EXAMPLES.search(path):
            continue
        if path.endswith("package.json"):
            try:
                data = json.loads(text)
            except ValueError:
                continue
            surface = any(data.get(k) for k in ("main", "module", "exports"))
            if surface and data.get("name") and not data.get("private"):
                return True
        elif path.endswith("pyproject.toml") and BUILD_SYSTEM.search(text):
            return True
    return False


def builds_an_app(source: dict[str, str], tracked: list[str]) -> bool:
    """Any supported framework's app, or a mounted React root, outside example folders."""
    apps = [app for _, _, _, app, _ in v1.held_out.FRAMEWORKS.values() if app]
    own = {p: t for p, t in source.items() if not EXAMPLES.search(p)}
    return (
        any(re.search(a, t) for a in apps for t in own.values())
        or any(MOUNTS.search(t) for t in own.values())
        or any(v1.held_out.NEXT_FILE.search(f) and not EXAMPLES.search(f) for f in tracked)
    )


def examine(slot: str, full: str, key: str) -> tuple[str | None, dict[str, Any], list[Any]]:
    facts: dict[str, Any] = {}
    owner, name = full.split("/")
    held = v1.held_out
    try:
        dest = history_clone(v1.ROOT, owner, name)
        head = _git(["rev-parse", "origin/HEAD"], cwd=dest).strip()
        facts["sha"] = head
        tracked = _git(["ls-tree", "-r", "--name-only", head], cwd=dest, timeout=120).splitlines()
        source = [f for f in tracked if held.SOURCE.search(f) and not held.SKIP.search(f)]
        facts["files"] = len(source)
        least = LIBRARY_FILES if slot == "library" else v1.FILES[0]
        if not least <= len(source) <= v1.FILES[1]:
            return f"{len(source)} source files", facts, []
        found = v1.merged_prs(dest, head)
        facts["mergedPrs"] = len(found)
        if len(found) < v1.MIN_PRS:
            return f"{len(found)} merged PRs in 24 months", facts, []
        checkout(dest, head)
    except (AnalysisError, subprocess.SubprocessError, OSError):
        return "clone or checkout failed", facts, []
    manifests = {f: held.read(dest / f) for f in tracked if held.MANIFEST.search(f)}
    joined = chr(10).join(manifests.values())
    texts = {f: held.read(dest / f) for f in source}
    if slot == "library":
        if not publishes(manifests):
            return "publishes no package", facts, []
        if builds_an_app(texts, source):
            return "builds an app: not a library", facts, []
    elif slot == "react":
        own = [f for f in source if COMPONENT.search(f) and not EXAMPLES.search(f)]
        facts["components"] = len(own)
        if not re.search(r'"react"\s*:', joined) or re.search(r'"next"\s*:', joined):
            return "not a React single-page app", facts, []
        if not any(MOUNTS.search(t) for f, t in texts.items() if not EXAMPLES.search(f)):
            return "mounts no root outside examples", facts, []
        if len(own) < MIN_COMPONENTS:
            return f"{len(own)} component files", facts, []
    else:
        _, _, dep, app, route = held.FRAMEWORKS[slot]
        if not re.search(dep, joined):
            return "framework not in a manifest", facts, []
        own_texts = {f: t for f, t in texts.items() if not EXAMPLES.search(f)}
        if slot == "nextjs":
            routes = sum(
                1 for f in own_texts if held.NEXT_FILE.search(f) or v1.NEXT_PAGES.search(f)
            )
            apps = int(routes > 0)
        else:
            apps = sum(1 for t in own_texts.values() if re.search(app, t))
            routes = sum(len(re.findall(route, t)) for t in own_texts.values())
        facts |= {"apps": apps, "routes": routes}
        if not apps:
            return "builds no app outside examples", facts, []
        if routes < v1.MIN_ROUTES:
            return f"{routes} route registrations", facts, []
    prs, looked = v1.pick_prs(dest, key, full, found)
    facts["prsLookedAt"] = looked
    if len(prs) < v1.PRS_PER_REPO:
        return f"only {len(prs)} PRs pass the PR rules", facts, []
    return None, facts, prs


def main() -> int:
    out = v1.HERE / f"cohort-{COHORT}.yaml"
    if out.exists():
        raise SystemExit(f"{out.name} exists: a cohort is chosen once")
    key = seed()
    names, owners = v1.known()
    sizes = {"small": 0, "medium": 0, "large": 0}
    taken: list[dict[str, Any]] = []
    walked: list[dict[str, Any]] = []
    looks: dict[str, set[str]] = {}
    found: dict[str, list[dict[str, Any]]] = {}
    empty: list[str] = []
    for slot, group, topic, languages in SLOTS:
        if topic not in found:
            found[topic] = v1.search(topic, languages)
        items = found[topic]
        print(f"{slot} ({topic}): {len(items)} candidates", flush=True)
        seen = looks.setdefault(topic, set())
        looked = 0
        hit = False
        for item in sorted(items, key=lambda i: v1.order(key, i["full_name"])):
            full = item["full_name"]
            if full in seen:
                continue
            if looked == v1.MAX_REPO_LOOKS:
                break
            seen.add(full)
            row: dict[str, Any] = {"slot": slot, "topic": topic, "repo": full}
            row["stars"] = item["stargazers_count"]
            licence = (item.get("license") or {}).get("spdx_id")
            reason: str | None = None
            prs: list[Any] = []
            if full.lower() in names or full.split("/")[0].lower() in owners:
                reason = "repository or owner already used"
            elif licence in (None, "NOASSERTION"):
                reason = "no recognised licence"
            elif v1.TEACHING.search(f"{item['name']} {item.get('description') or ''}"):
                reason = "teaching material or template"
            else:
                looked += 1
                reason, facts, prs = examine(slot, full, key)
                row |= facts
                if reason is None and sizes[v1.size_class(row["files"])] == PER_SIZE:
                    reason = f"already {PER_SIZE} {v1.size_class(row['files'])} repositories"
            walked.append({**row, "reason": reason})
            if reason is not None:
                continue
            owner, name = full.split("/")
            size = v1.size_class(row["files"])
            sizes[size] += 1
            owners.add(owner.lower())
            taken.append(
                {"owner": owner, "name": name, "sha": row["sha"], "group": group,
                 "framework": slot, "topic": topic, "size": size, "license": licence, "prs": prs}
            )  # fmt: skip
            print(f"  took {full} ({row['files']} files, {row['mergedPrs']} PRs)", flush=True)
            hit = True
            break
        if not hit:
            empty.append(f"{slot} ({topic})")
            print("  nothing passed", flush=True)
    head = (
        f"# Blind cohort {COHORT}, chosen by select_repos_v2.py on "
        f"{datetime.now(UTC).date().isoformat()}. Rule: ../repository-selection-v2.md\n"
        "# Don't read these repositories or their PRs until the engine is frozen.\n"
    )
    doc = {"seed": key, "emptySlots": empty, "repos": taken}
    out.write_text(head + yaml.safe_dump(doc, sort_keys=False), encoding="utf-8", newline="\n")
    (v1.HERE / f"cohort-{COHORT}-selection.json").write_text(
        json.dumps({"seed": key, "walked": walked}, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{len(taken)} repositories, {sum(len(t['prs']) for t in taken)} PRs; empty: {empty}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
