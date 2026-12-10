"""Choose a blind cohort by the rule in benchmark/repository-selection-v1.md.

Text search and git metadata only: Evident's analysis never runs, and repo code never does.
Usage (from engine/): uv run python ../benchmark/blind/select_repos.py <cohort-number>
      uv run python ../benchmark/blind/select_repos.py <cohort-number> --fill <framework>
      uv run python ../benchmark/blind/select_repos.py --check <framework> <owner/name>
Prints names and counts, never PR titles. Writes cohort-N.yaml (what was taken) and
cohort-N-selection.json (every candidate walked and why it was rejected).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from evident.models import AnalysisError
from evident.prbench import _MERGE, _SQUASH, _reject, checkout, history_clone
from evident.repo import _git

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POLICY = "benchmark/repository-selection-v1.md"
sys.path.insert(0, str(ROOT / "benchmark" / "held-out"))
import select_repos as held_out  # noqa: E402  (the structure benchmark's checks, reused)

PAGES = 3
STARS = "50..20000"
PUSHED = "2026-06-01"
FILES = (30, 3000)
MIN_ROUTES = 10
MIN_PRS = 15
MONTHS_24 = timedelta(days=730)
PRS_PER_REPO = 3
MAX_PR_LOOKS = 40
MAX_REPO_LOOKS = 40
PER_SIZE = 3
MAX_KB = 200_000
TEACHING = re.compile(
    r"(?i)boiler-?plate|template|starter|example|sample|tutorial|course|demo\b|awesome|playground"
)
NEXT_PAGES = re.compile(r"(^|/)pages/.*\.[jt]sx?$")


def seed() -> str:
    """The commit that added the policy. The policy must be committed and unchanged."""
    dirty = _git(["status", "--porcelain", "--", POLICY, "benchmark/blind"], cwd=ROOT).strip()
    added = _git(["log", "--diff-filter=A", "--format=%H", "--", POLICY], cwd=ROOT).split()
    if dirty or not added:
        raise SystemExit(f"commit {POLICY} and this script first")
    return added[-1]


def order(key: str, name: str) -> str:
    return hashlib.sha256(f"{key}{name}".encode()).hexdigest()


def size_class(files: int) -> str:
    return "small" if files < 150 else "medium" if files < 600 else "large"


def search(topic: str, languages: tuple[str, ...]) -> list[dict[str, Any]]:
    langs = " ".join(f"language:{lang}" for lang in languages)
    q = (
        f"topic:{topic} {langs} archived:false fork:false stars:{STARS} "
        f"pushed:>={PUSHED} size:<{MAX_KB}"
    )
    items: list[dict[str, Any]] = []
    for page in range(1, PAGES + 1):
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
            {"q": q, "sort": "stars", "order": "desc", "per_page": 100, "page": page}
        )
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "benchmark-selection",
                "Accept": "application/vnd.github+json",
            },
        )
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 (fixed https URL)
                    body = json.load(r)
                got = body["items"]
                expected = min(100, max(0, body["total_count"] - 100 * (page - 1)))
                if body.get("incomplete_results") or len(got) < expected:
                    raise OSError("short answer from the search API")
                break
            except OSError:
                time.sleep(30 * (attempt + 1))
        else:
            raise SystemExit(f"search failed: {topic}")
        items += got
        time.sleep(7)  # search API rate limit
        if len(got) < 100:
            break
    return items


def known() -> tuple[set[str], set[str]]:
    """Repositories already used anywhere, and their owners."""
    names = set(held_out.SEEN) | held_out.development_repos()
    files = [HERE.parent / "held-out" / "repos.yaml", *HERE.glob("cohort-*.yaml")]
    for f in files:
        names |= {
            f"{o}/{n}"
            for o, n in re.findall(r"owner:\s*(\S+)\s+name:\s*(\S+)", f.read_text("utf-8"))
        }
    names = {n.lower() for n in names}
    return names, {n.split("/")[0] for n in names}


def merged_prs(dest: Path, head: str) -> list[dict[str, Any]]:
    since = int((datetime.now(UTC) - MONTHS_24).timestamp())
    log = _git(
        ["log", "--first-parent", f"--since=@{since}", "--format=%H%x1f%P%x1f%an%x1f%s", head],
        cwd=dest,
        timeout=300,
    )
    out = []
    for line in log.splitlines():
        sha, parents, author, subject = line.split("\x1f", 3)
        ps = parents.split()
        merge, squash = _MERGE.match(subject), _SQUASH.search(subject)
        if len(ps) == 2 and merge:
            out.append({"number": int(merge[1]), "head": ps[1], "first": ps[0]})
        elif len(ps) == 1 and squash:
            out.append({"number": int(squash[1]), "head": sha, "first": ps[0], "squash": True})
        else:
            continue
        out[-1] |= {"author": author, "subject": subject}
    return out


def pick_prs(dest: Path, key: str, repo: str, found: list[dict[str, Any]]) -> tuple[list[Any], int]:
    """The first PRS_PER_REPO that pass the PR rules, in hash order."""
    picked: list[Any] = []
    looked = 0
    for pr in sorted(found, key=lambda p: order(key, f"{repo}#{p['number']}")):
        if len(picked) == PRS_PER_REPO or looked == MAX_PR_LOOKS:
            break
        looked += 1
        try:
            base = (
                pr["first"]
                if pr.get("squash")
                else _git(["merge-base", pr["first"], pr["head"]], cwd=dest).strip()
            )
            if _reject(dest, base, pr["head"], pr["author"], pr["subject"]) is None:
                picked.append({"number": pr["number"], "base": base, "head": pr["head"]})
        except AnalysisError:
            continue  # a commit the server no longer serves
    return picked, looked


def examine(framework: str, full: str, key: str) -> tuple[str | None, dict[str, Any], list[Any]]:
    """(reason it fails or None, facts, PRs)."""
    _, _, dep, app, route = held_out.FRAMEWORKS[framework]
    facts: dict[str, Any] = {}
    owner, name = full.split("/")
    try:
        dest = history_clone(ROOT, owner, name)
        head = _git(["rev-parse", "origin/HEAD"], cwd=dest).strip()
        facts["sha"] = head
        tracked = _git(["ls-tree", "-r", "--name-only", head], cwd=dest, timeout=120).splitlines()
        source = [f for f in tracked if held_out.SOURCE.search(f) and not held_out.SKIP.search(f)]
        facts["files"] = len(source)
        if not FILES[0] <= len(source) <= FILES[1]:
            return f"{len(source)} source files", facts, []
        found = merged_prs(dest, head)
        facts["mergedPrs"] = len(found)
        if len(found) < MIN_PRS:
            return f"{len(found)} merged PRs in 24 months", facts, []
        checkout(dest, head)
    except (AnalysisError, subprocess.SubprocessError, OSError):
        return "clone or checkout failed", facts, []
    manifests = chr(10).join(
        held_out.read(dest / f) for f in tracked if held_out.MANIFEST.search(f)
    )
    if not re.search(dep, manifests):
        return "framework not in a manifest", facts, []
    if framework == "nextjs":
        routes = sum(1 for f in source if held_out.NEXT_FILE.search(f) or NEXT_PAGES.search(f))
        apps = int(routes > 0)
    else:
        texts = [held_out.read(dest / f) for f in source]
        apps = sum(1 for t in texts if re.search(app, t))
        routes = sum(len(re.findall(route, t)) for t in texts)
    facts |= {"apps": apps, "routes": routes}
    if not apps:
        return "builds no app", facts, []
    if routes < MIN_ROUTES:
        return f"{routes} route registrations", facts, []
    prs, looked = pick_prs(dest, key, full, found)
    facts["prsLookedAt"] = looked
    if len(prs) < PRS_PER_REPO:
        return f"only {len(prs)} PRs pass the PR rules", facts, []
    return None, facts, prs


def main() -> int:
    if sys.argv[1:2] == ["--check"]:
        reason, facts, prs = examine(sys.argv[2], sys.argv[3], "check")
        print(reason, facts, len(prs))
        return 0
    cohort = int(sys.argv[1])
    fill = sys.argv[3] if sys.argv[2:3] == ["--fill"] else None
    out = HERE / f"cohort-{cohort}.yaml"
    if out.exists() and fill is None:
        raise SystemExit(f"{out.name} exists: a cohort is chosen once")
    key = seed()
    names, owners = known()
    sizes = {"small": 0, "medium": 0, "large": 0}
    taken: list[dict[str, Any]] = []
    walked: list[dict[str, Any]] = []
    if fill is not None:  # a framework whose search failed; same seed, same rule
        earlier = yaml.safe_load(out.read_text(encoding="utf-8"))
        log = json.loads((HERE / f"cohort-{cohort}-selection.json").read_text("utf-8"))
        taken, walked, key = earlier["repos"], log["walked"], earlier["seed"]
        if any(t["framework"] == fill for t in taken):
            raise SystemExit(f"{fill} already has a repository")
        for t in taken:
            sizes[t["size"]] += 1
    for framework, (topic, languages, *_) in held_out.FRAMEWORKS.items():
        if fill not in (None, framework):
            continue
        items = search(topic, languages)
        print(f"{framework}: {len(items)} candidates", flush=True)
        looked = 0
        for item in sorted(items, key=lambda i: order(key, i["full_name"])):
            full = item["full_name"]
            row: dict[str, Any] = {"framework": framework, "repo": full}
            row["stars"] = item["stargazers_count"]
            licence = (item.get("license") or {}).get("spdx_id")
            reason: str | None = None
            prs: list[Any] = []
            if looked == MAX_REPO_LOOKS:
                break
            if full.lower() in names or full.split("/")[0].lower() in owners:
                reason = "repository or owner already used"
            elif licence in (None, "NOASSERTION"):
                reason = "no recognised licence"
            elif TEACHING.search(f"{item['name']} {item.get('description') or ''}"):
                reason = "teaching material or template"
            else:
                looked += 1
                reason, facts, prs = examine(framework, full, key)
                row |= facts
                if reason is None and sizes[size_class(row["files"])] == PER_SIZE:
                    reason = f"already {PER_SIZE} {size_class(row['files'])} repositories"
            walked.append({**row, "reason": reason})
            if reason is not None:
                continue
            owner, name = full.split("/")
            sizes[size_class(row["files"])] += 1
            owners.add(owner.lower())
            taken.append(
                {"owner": owner, "name": name, "sha": row["sha"], "framework": framework,
                 "size": size_class(row["files"]), "license": licence, "prs": prs}
            )  # fmt: skip
            print(f"  took {full} ({row['files']} files, {row['mergedPrs']} PRs)", flush=True)
            break
        else:
            print("  nothing passed", flush=True)
    head = (
        f"# Blind cohort {cohort}, chosen by select_repos.py on "
        f"{datetime.now(UTC).date().isoformat()}. Rule: ../repository-selection-v1.md\n"
        "# Don't read these repositories or their PRs until the engine is frozen.\n"
    )
    doc = {"seed": key, "repos": taken}
    out.write_text(head + yaml.safe_dump(doc, sort_keys=False), encoding="utf-8", newline="\n")
    (HERE / f"cohort-{cohort}-selection.json").write_text(
        json.dumps({"seed": key, "walked": walked}, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{len(taken)} repositories, {sum(len(t['prs']) for t in taken)} PRs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
