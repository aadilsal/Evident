"""Choose the held-out repos by a fixed rule (docs/adr/0009-held-out-benchmark.md).

Text search only: never imports Evident, never runs repo code. Clones are read-only and shallow.
Usage: python benchmark/held-out/select_repos.py <clone-dir> [--no-orm FRAMEWORK]
`--replace FRAMEWORK...` takes one more repo per framework, for repos moved to development.
`--no-orm` reruns one framework without the ORM check and adds to the log (ADR-0009, Amendments).
Writes benchmark/held-out/selection.json: what was taken, and why each other repo wasn't.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

PER_FRAMEWORK = 3
MAX_CANDIDATES = 100
MAX_KB = 15_000
FILES = (10, 150)
ROUTES = (8, 80)
MAX_APPS = 3
HERE = Path(__file__).resolve().parent

JS = ("TypeScript", "JavaScript")
PY = ("Python",)
JS_ORM = re.compile(r'"(prisma|@prisma/client|drizzle-orm|typeorm|mongoose)"\s*:')
PY_ORM = re.compile(r"(?im)^[\s\"']*(sqlalchemy|sqlmodel|flask[-_]sqlalchemy|django)\b")
JS_VERB = r"\.(get|post|put|patch|delete|all)\(\s*['\"`/\w]"
# name: (topic, languages, dependency, app construction, route registration)
FRAMEWORKS: dict[str, tuple[str, tuple[str, ...], str, str, str]] = {
    "nextjs": ("nextjs", JS, r'"next"\s*:', r"", r""),
    "express": (
        "express",
        JS,
        r'"express"\s*:',
        r"\bexpress\(\)",
        r"\b(app|\w*[rR]outer?s?)" + JS_VERB,
    ),
    "nestjs": (
        "nestjs",
        JS,
        r'"@nestjs/core"\s*:',
        r"NestFactory\.create",
        r"@(Get|Post|Put|Patch|Delete|All)\(",
    ),
    "fastify": (
        "fastify",
        JS,
        r'"fastify"\s*:',
        r"\b[fF]astify\(",
        r"\b(app|fastify|server|instance|\w*[rR]outer?s?)"
        + JS_VERB
        + r"|\.route\(\s*\{",
    ),
    "fastapi": (
        "fastapi",
        PY,
        r"(?im)^[\s\"']*fastapi\b",
        r"\bFastAPI\(",
        r"@\w+\.(get|post|put|patch|delete|api_route)\(",
    ),
    "flask": (
        "flask",
        PY,
        r"(?im)^[\s\"']*flask\b",
        r"\bFlask\(__name__",
        r"@\w+\.(route|get|post|put|patch|delete)\(|\.add_url_rule\(",
    ),
    "django": (
        "django",
        PY,
        r"(?im)^[\s\"']*django\b",
        r"(?m)^ROOT_URLCONF",
        r"\b(re_)?path\(\s*f?r?['\"]|\.register\(\s*r?['\"]",
    ),
}
NEXT_FILE = re.compile(r"(^|/)app/(.*/)?(page|route|layout)\.[cm]?[jt]sx?$")
SOURCE = re.compile(r"\.(py|[cm]?[jt]sx?)$")
SKIP = re.compile(
    r"(^|/)(node_modules|dist|build|out|vendor|generated|migrations|\.[^/]+|tests?|__tests__|e2e|spec|"
    r"cypress)/|\.(test|spec|d)\.[jt]sx?$|(^|/)(test_[^/]*|conftest|tests)\.py$"
)
MANIFEST = re.compile(
    r"(^|/)(package\.json|requirements[^/]*\.txt|pyproject\.toml|Pipfile)$"
)
# Already used to develop or inspect the engine (ADR-0009).
SEEN = {
    "umami-software/umami",
    "gothinkster/node-express-realworld-example-app",
    "lujakob/nestjs-realworld-example-app",
    "fastapi/full-stack-fastapi-template",
    "healthchecks/healthchecks",
    "miguelgrinberg/microblog",
    "fastify/demo",
    "hagopj13/node-express-boilerplate",
    "nsidnev/fastapi-realworld-example-app",
    "getredash/redash",
    "documenso/documenso",
}


def development_repos() -> set[str]:
    text = (HERE.parent / "repos.yaml").read_text(encoding="utf-8")
    pairs = re.findall(r"owner:\s*(\S+)\s+name:\s*(\S+)", text)
    return {f"{o}/{n}" for o, n in pairs}


def candidates(topic: str, languages: tuple[str, ...]) -> list[dict]:
    """Search order is the selection order: most stars first."""
    langs = " ".join(f"language:{lang}" for lang in languages)
    q = f"topic:{topic} {langs} archived:false fork:false size:<{MAX_KB} pushed:>2023-01-01"
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": q, "sort": "stars", "order": "desc", "per_page": MAX_CANDIDATES}
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "benchmark-selection",
            "Accept": "application/vnd.github+json",
        },
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)["items"]
        except OSError:
            time.sleep(30 * (attempt + 1))
    raise SystemExit(f"search failed: {topic}")


def clone(full: str, dest: Path) -> bool:
    if (dest / ".git").is_dir():
        return True
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.symlinks=false",
        "clone",
        "-q",
    ]
    cmd += [
        "--depth",
        "1",
        "--single-branch",
        f"https://github.com/{full}.git",
        str(dest),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
    except (subprocess.SubprocessError, OSError):
        return False
    return True


def tracked(repo: Path) -> list[str]:
    cmd = ["git", "-c", "core.quotepath=off", "-C", str(repo), "ls-files"]
    out = subprocess.run(cmd, check=True, capture_output=True)
    return out.stdout.decode("utf-8", "replace").splitlines()


def read(path: Path) -> str:
    try:
        return (
            path.read_text(encoding="utf-8", errors="replace")
            if path.stat().st_size < 10**6
            else ""
        )
    except OSError:
        return ""


def check(name: str, repo: Path, need_orm: bool = True) -> tuple[str | None, dict]:
    """(reason it fails or None, facts)."""
    _, languages, dep, app, route = FRAMEWORKS[name]
    files = tracked(repo)
    manifests = "\n".join(read(repo / f) for f in files if MANIFEST.search(f))
    facts: dict = {}
    if not re.search(dep, manifests):
        return "framework not in a manifest", facts
    if need_orm and not (JS_ORM if languages == JS else PY_ORM).search(manifests):
        return "no supported ORM in a manifest", facts
    source = [f for f in files if SOURCE.search(f) and not SKIP.search(f)]
    facts["files"] = len(source)
    if not FILES[0] <= len(source) <= FILES[1]:
        return f"{len(source)} source files", facts
    if name == "nextjs":
        apps = 1 if any(NEXT_FILE.search(f) for f in source) else 0
        routes = sum(1 for f in source if NEXT_FILE.search(f))
    else:
        texts = [read(repo / f) for f in source]
        apps = sum(1 for t in texts if re.search(app, t))
        routes = sum(len(re.findall(route, t)) for t in texts)
    facts |= {"apps": apps, "routes": routes}
    if not 1 <= apps <= MAX_APPS:
        return f"{apps} app constructions", facts
    if not ROUTES[0] <= routes <= ROUTES[1]:
        return f"{routes} route registrations", facts
    return None, facts


def main() -> None:
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    seen = {s.lower() for s in SEEN | development_repos()}
    owners: set[str] = set()
    log: dict = {"taken": [], "rejected": []}
    replace = sys.argv[3:] if sys.argv[2:3] == ["--replace"] else []
    waived = sys.argv[3] if sys.argv[2:3] == ["--no-orm"] else None
    if waived or replace:
        log = json.loads((HERE / "selection.json").read_text(encoding="utf-8"))
        owners = {t["repo"].split("/")[0] for t in log["taken"]}
    for name, (topic, languages, *_) in FRAMEWORKS.items():
        if (waived and name != waived) or (replace and name not in replace):
            continue
        taken = 0
        for item in candidates(topic, languages):
            if taken == (1 if replace else PER_FRAMEWORK):
                break
            full = item["full_name"]
            owner = item["owner"]["login"]
            row = {"framework": name, "repo": full, "stars": item["stargazers_count"]}
            if waived:
                row["pass"] = "no ORM check"
            if replace:
                row["pass"] = "replacement"
            licence = (item.get("license") or {}).get("spdx_id")
            reason: str | None = None
            if full.lower() in seen or owner.lower() == "aadilsal":
                reason = "already used in development"
            elif owner in owners:
                reason = "owner already in the set"
            elif licence in (None, "NOASSERTION"):
                reason = "no recognised licence"
            elif any(t["repo"] == full for t in log["taken"]):
                reason = "already taken"
            else:
                dest = root / full.replace("/", "__")
                if not clone(full, dest):
                    reason = "clone failed"
                else:
                    reason, facts = check(name, dest, need_orm=not waived)
                    row |= facts
            if reason is not None:
                log["rejected"].append({**row, "reason": reason})
                continue
            head = subprocess.run(
                ["git", "-C", str(dest), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
            )
            log["taken"].append(
                {**row, "sha": head.stdout.decode().strip(), "license": licence}
            )
            owners.add(owner)
            taken += 1
            print(name, full, row, flush=True)
        (HERE / "selection.json").write_text(
            json.dumps(log, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
        time.sleep(8)  # search API rate limit


if __name__ == "__main__":
    main()
