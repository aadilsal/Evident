"""One pull request, start to finish (ADR-0012, ADR-0013): a check run, the two commits fetched
into a temporary directory, `evident diff` in a child process, then the check run's result and,
only when there's something to say, the sticky comment.

The repository is read as text, never run (docs/security.md). Nothing from it is stored: the
temporary directory is removed when the job ends, and the token never touches disk or argv."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import logging
import multiprocessing as mp
import os
import re
import shutil
import subprocess
import tempfile
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evident.models import AnalysisError
from evident.repo import _SAFE_GIT, CLONE_TIMEOUT_S, MAX_REPO_BYTES
from evident.service.code import read
from evident.service.comment import FOOTER, NOTHING, render
from evident.service.github import GitHub, GitHubError, app_jwt

JSON = dict[str, Any]
_OWNER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
KILLED = 9  # SIGKILL; the name is missing on Windows
FAILED = "Evident couldn't analyse this PR"
MEMORY_MAX = Path("/sys/fs/cgroup/memory.max")  # the container's limit (cgroup v2)
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PrJob:
    installation: int
    owner: str
    repo: str
    number: int
    base: str  # the base branch's commit when the event was sent
    head: str

    def __post_init__(self) -> None:
        # Webhook data reaches git and URLs only through these checks.
        ok = _OWNER.match(self.owner) and _REPO.match(self.repo) and ".." not in self.repo
        if not (ok and _SHA.match(self.base) and _SHA.match(self.head) and self.number > 0):
            raise ValueError("invalid pull request job")

    @classmethod
    def from_event(cls, event: JSON) -> PrJob:
        pr = event["pull_request"]
        return cls(
            installation=int(event["installation"]["id"]),
            owner=str(event["repository"]["owner"]["login"]),
            repo=str(event["repository"]["name"]),
            number=int(pr["number"]),
            base=str(pr["base"]["sha"]),
            head=str(pr["head"]["sha"]),
        )


def _git_env(token: str) -> dict[str, str]:
    """The token as an HTTP header in git's environment config: not in argv, URLs or files."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }


def fetch(dest: Path, job: PrJob, token: str, base: str) -> None:
    """The merge base and the head, one commit deep each; the head checked out."""

    def git(*args: str) -> None:
        try:
            subprocess.run(
                [*_SAFE_GIT, *args],
                cwd=dest,
                env=_git_env(token),
                capture_output=True,
                timeout=CLONE_TIMEOUT_S,
                check=True,
            )
        except subprocess.TimeoutExpired as exc:
            raise AnalysisError(
                f"git {args[0]} took longer than {CLONE_TIMEOUT_S} seconds, the current limit"
            ) from exc
        except subprocess.CalledProcessError as exc:
            if b"No space left on device" in (exc.stderr or b""):
                room = shutil.disk_usage(dest).total >> 20
                raise AnalysisError(
                    f"this PR's files don't fit in the {room} MB the server sets aside for them"
                ) from exc
            if exc.returncode == -KILLED:
                raise AnalysisError(_killed()) from exc
            raise AnalysisError(f"git {args[0]} failed") from exc  # stderr may name the URL

    git("init", "-q")
    git("remote", "add", "origin", f"https://github.com/{job.owner}/{job.repo}.git")
    git("fetch", "-q", "--depth", "1", "--no-tags", "origin", base, job.head)
    git("checkout", "-q", "--detach", job.head)
    (dest / ".git" / "info" / "exclude").write_text(".evident/\n", encoding="utf-8")


def _killed() -> str:
    """The container stops whatever goes over its memory limit, without a message."""
    limit = ""
    with contextlib.suppress(OSError, ValueError):
        limit = f" ({int(MEMORY_MAX.read_text(encoding='ascii')) >> 20} MB)"
    return f"the server stopped it, most likely because it needed more memory than allowed{limit}"


def _child(root: str, base: str, head: str, out: str) -> None:
    """In the child process: `evident diff --json`, plus which models need no migration."""
    from evident.cli import main

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main(["diff", base, head, "--repo", root, "--json", "--no-llm",
              "--limit", "1000", "--fail-on", "never"])  # fmt: skip
    diff = json.loads(buf.getvalue())
    if diff.get("error"):  # Evident's own words: a limit, or what it couldn't do
        Path(out).write_text(json.dumps({"error": str(diff["error"])[:300]}), encoding="utf-8")
        return
    graph = json.loads((Path(root) / ".evident" / "graph.json").read_text(encoding="utf-8"))
    schemaless = [
        n["id"]
        for n in graph.get("nodes", [])
        if n.get("type") == "model" and (n.get("attrs") or {}).get("orm") == "mongoose"
    ]
    Path(out).write_text(json.dumps({"diff": diff, "schemaless": schemaless}), encoding="utf-8")


def _result(out: Path) -> tuple[JSON, frozenset[str]]:
    data = json.loads(out.read_text(encoding="utf-8"))
    if "error" in data:
        raise AnalysisError(data["error"])
    return data["diff"], frozenset(data["schemaless"])


def analyse(root: Path, base: str, head: str, timeout_s: int) -> tuple[JSON, frozenset[str]]:
    """Run in a separate process, so a timeout can kill it and a crash can't take the worker."""
    out = root.parent / "result.json"
    child = mp.get_context("spawn").Process(
        target=_child, args=(str(root), base, head, str(out)), daemon=True
    )
    child.start()
    child.join(timeout_s)
    if child.is_alive():
        child.kill()
        child.join(5)
        raise AnalysisError(f"the analysis took longer than {timeout_s} seconds, the current limit")
    if child.exitcode == -KILLED:
        raise AnalysisError(_killed())
    if child.exitcode != 0 or not out.is_file():
        raise AnalysisError("the analysis stopped without giving a reason")
    return _result(out)


@dataclass
class Deps:
    """What the job talks to; tests replace them."""

    app: Callable[[], GitHub]
    as_installation: Callable[[str], GitHub]
    fetch: Callable[[Path, PrJob, str, str], None] = fetch
    analyse: Callable[[Path, str, str, int], tuple[JSON, frozenset[str]]] = analyse


def live_deps(app_id: str, private_key: str) -> Deps:
    return Deps(app=lambda: GitHub(app_jwt(app_id, private_key)), as_installation=GitHub)


def run_pr(job: PrJob, deps: Deps, timeout_s: int) -> str:
    """Returns what happened: commented, quiet, or failed. Never raises past the check run."""
    token = deps.app().installation_token(job.installation, job.repo)
    gh = deps.as_installation(token)
    check = gh.start_check(job.owner, job.repo, job.head)
    tmp = Path(tempfile.mkdtemp(prefix="evident-pr-"))
    try:
        size = gh.tree_bytes(job.owner, job.repo, job.head)  # what's fetched, not the history
        if size > MAX_REPO_BYTES:
            raise AnalysisError(
                f"this commit has {size / (1 << 20):,.0f} MB of files, "
                f"and the most Evident can fetch today is {MAX_REPO_BYTES >> 20} MB"
            )
        base = gh.merge_base(job.owner, job.repo, job.base, job.head)
        if not _SHA.match(base):
            raise AnalysisError("no merge base")
        root = tmp / "repo"
        root.mkdir()
        deps.fetch(root, job, token, base)
        diff, schemaless = deps.analyse(root, base, job.head, timeout_s)
        code = read(root, base, diff)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, AnalysisError) else "internal error"
        if not isinstance(exc, AnalysisError):  # type and frames only: a message may hold a secret
            log.error(
                "pr analysis failed for %s/%s#%s: %s\n%s",
                job.owner,
                job.repo,
                job.number,
                type(exc).__name__,
                "".join(traceback.format_tb(exc.__traceback__)),
            )
        gh.finish_check(
            job.owner, job.repo, check, "neutral", f"{FAILED}: {reason}", f"{FAILED}: {reason}."
        )
        return "failed"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    c = render(diff, f"{job.owner}/{job.repo}", job.head, schemaless, code)
    conclusion = "success" if c.risk == "LOW" else "neutral"
    gh.finish_check(job.owner, job.repo, check, conclusion, c.title, c.body)
    if c.worth:
        gh.put_comment(job.owner, job.repo, job.number, f"{c.body}\n{FOOTER}")
    elif gh.our_comment(job.owner, job.repo, job.number) is not None:
        gh.put_comment(job.owner, job.repo, job.number, NOTHING)  # an older finding is gone
    try:  # extra: the check run and the comment already carry everything
        gh.put_review(job.owner, job.repo, job.number, job.head, c.inline if c.worth else ())
    except GitHubError as exc:
        log.warning("inline notes failed for %s/%s#%s: %s", job.owner, job.repo, job.number, exc)
    return "commented" if c.worth else "quiet"
