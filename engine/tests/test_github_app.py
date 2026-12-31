"""The GitHub App (ADR-0012): webhook in, check run and sticky comment out. GitHub is faked;
the analysis is real, on a two-commit fixture repo."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from evident.models import AnalysisError
from evident.service.api import create_app
from evident.service.broker import MemoryBroker
from evident.service.code import Code, clip, quoted, read
from evident.service.comment import FOOTER, NOTHING, render
from evident.service.config import Settings
from evident.service.github import (
    INLINE_MARKER,
    MARKER,
    MAX_NOTES,
    GitHub,
    GitHubError,
    app_jwt,
    verify_signature,
)
from evident.service.notes import Inline
from evident.service.pr import (
    FAILED,
    Deps,
    PrJob,
    _child,
    _git_env,
    _killed,
    _result,
    analyse,
    run_pr,
)
from evident.service.store import MemoryStore
from evident.service.uses import decides

from .graph_helpers import git_repo

SECRET = "s3cret"  # noqa: S105 (a test value)
SHA_A, SHA_B = "a" * 40, "b" * 40


def _event(action: str = "opened", **pr: Any) -> dict[str, Any]:
    return {
        "action": action,
        "installation": {"id": 7},
        "repository": {"name": "shop", "owner": {"login": "acme"}},
        "pull_request": {
            "number": 12,
            "state": "open",
            "draft": False,
            "base": {"sha": SHA_A},
            "head": {"sha": SHA_B},
            **pr,
        },
    }


def _sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _client(secret: str = SECRET) -> tuple[TestClient, MemoryBroker]:
    broker = MemoryBroker()
    settings = Settings.from_env()
    settings = Settings(**{**settings.__dict__, "github_webhook_secret": secret})
    return TestClient(create_app(MemoryStore(), broker, settings)), broker


def _post(
    client: TestClient, event: dict[str, Any], kind: str = "pull_request", sig: str | None = None
) -> Any:
    body = json.dumps(event).encode()
    headers = {"X-GitHub-Event": kind, "X-Hub-Signature-256": sig or _sign(body)}
    return client.post("/api/github/webhook", content=body, headers=headers)


# --- signatures and tokens ---------------------------------------------------------------------


def test_only_the_shared_secret_signs_a_webhook() -> None:
    body = b'{"a": 1}'
    assert verify_signature(SECRET, body, _sign(body))
    assert not verify_signature(SECRET, body, _sign(body, "other"))
    assert not verify_signature(SECRET, body + b" ", _sign(body))
    assert not verify_signature("", body, _sign(body, ""))  # unset secret: nothing verifies
    assert not verify_signature(SECRET, body, None)


def test_the_app_token_is_short_lived_and_signed_with_the_app_key() -> None:
    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    token = app_jwt("123", pem, now=1_000_000)
    claims = jwt.decode(
        token, key.public_key(), algorithms=["RS256"], options={"verify_exp": False}
    )
    assert claims == {"iat": 999_940, "exp": 1_000_540, "iss": "123"}


def test_the_job_token_reaches_git_only_through_its_environment() -> None:
    env = _git_env("ghs_secret")
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert "ghs_secret" not in env["GIT_CONFIG_VALUE_0"]  # base64 in a header, not a URL


# --- webhook ------------------------------------------------------------------------------------


def test_the_webhook_is_off_until_a_secret_is_configured() -> None:
    client, broker = _client(secret="")
    assert _post(client, _event()).status_code == 404
    assert broker.prs == {}


def test_a_webhook_with_a_bad_signature_is_refused() -> None:
    client, broker = _client()
    assert _post(client, _event(), sig="sha256=" + "0" * 64).status_code == 401
    assert broker.prs == {}


def test_an_opened_pr_queues_one_job_per_commit() -> None:
    client, broker = _client()
    res = _post(client, _event())
    assert res.status_code == 202
    assert _post(client, _event("synchronize")).status_code == 202  # same commit: same job
    assert list(broker.prs) == [f"pr:acme/shop#12@{SHA_B}"]
    assert broker.prs[f"pr:acme/shop#12@{SHA_B}"] == {
        "installation": 7, "owner": "acme", "repo": "shop", "number": 12,
        "base": SHA_A, "head": SHA_B,
    }  # fmt: skip


def test_one_installation_cant_queue_more_than_its_hourly_limit() -> None:
    broker = MemoryBroker()
    settings = Settings.from_env()
    settings = Settings(
        **{**settings.__dict__, "github_webhook_secret": SECRET, "pr_limit_per_hour": 2}
    )
    client = TestClient(create_app(MemoryStore(), broker, settings))
    heads = ["c" * 40, "d" * 40, "e" * 40]
    for head in heads:
        assert _post(client, _event(head={"sha": head})).status_code == 202
    assert list(broker.prs) == [f"pr:acme/shop#12@{h}" for h in heads[:2]]
    other = _event(head={"sha": "f" * 40})
    other["installation"] = {"id": 8}
    assert _post(client, other).json() == {"queued": f"pr:acme/shop#12@{'f' * 40}"}


@pytest.mark.parametrize(
    ("event", "kind"),
    [
        (_event("closed"), "pull_request"),
        (_event(draft=True), "pull_request"),
        (_event("labeled"), "pull_request"),
        ({"action": "created", "installation": {"id": 7}}, "installation"),
    ],
)
def test_other_events_queue_nothing(event: dict[str, Any], kind: str) -> None:
    client, broker = _client()
    assert _post(client, event, kind).status_code == 202
    assert broker.prs == {}


def test_webhook_data_reaches_git_only_after_validation() -> None:
    client, broker = _client()
    bad = _event()
    bad["repository"]["name"] = "../etc"
    assert _post(client, bad).status_code == 400
    bad = _event(head={"sha": "HEAD --upload-pack=x"})
    assert _post(client, bad).status_code == 400
    assert broker.prs == {}


# --- the job ------------------------------------------------------------------------------------


class FakeGitHub:
    """Records what the job does on GitHub."""

    def __init__(self, comment: int | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.comment = comment
        self.body: str | None = None

    def installation_token(self, installation_id: int, repo: str) -> str:
        self.calls.append(("token", (installation_id, repo)))
        return "ghs_test"

    def tree_bytes(self, owner: str, repo: str, commit: str) -> int:
        self.calls.append(("tree", commit))
        return self.tree

    def merge_base(self, owner: str, repo: str, base: str, head: str) -> str:
        return self.base

    def start_check(self, owner: str, repo: str, head: str) -> int:
        self.calls.append(("check", head))
        return 99

    def finish_check(
        self, owner: str, repo: str, check_id: int, conclusion: str, title: str, summary: str
    ) -> None:
        self.calls.append(("done", (conclusion, title)))
        self.summary = summary

    def our_comment(self, owner: str, repo: str, number: int) -> int | None:
        return self.comment

    def put_comment(self, owner: str, repo: str, number: int, body: str) -> None:
        self.calls.append(("comment", number))
        self.body = body

    def put_review(
        self, owner: str, repo: str, number: int, head: str, notes: Sequence[Inline]
    ) -> None:
        self.calls.append(("review", (head, tuple(notes))))
        if self.review_error:
            raise GitHubError("GitHub POST /repos/acme/shop/pulls/12/reviews: 422")

    base = SHA_A
    review_error = False
    tree = 10


BASE = {
    "package.json": '{"name": "shop", "private": true, "dependencies": {"express": "4"}}',
    "lib/price.js": (
        "function total(items) {\n  return items.length;\n}\nmodule.exports = { total };\n"
    ),
    "routes/cart.js": (
        "const express = require('express');\n"
        "const { total } = require('../lib/price');\n"
        "const router = express.Router();\n"
        "router.get('/cart', (req, res) => res.json({ total: total([]) }));\n"
        "module.exports = router;\n"
    ),
    "app.js": (
        "const express = require('express');\n"
        "const app = express();\n"
        "app.use('/api', require('./routes/cart'));\n"
        "app.listen(3000);\n"
    ),
}


def _repo(tmp_path: Path, files: dict[str, str], changes: dict[str, str]) -> tuple[Path, str, str]:
    base, head = tmp_path / "base", tmp_path / "head"
    for root, tree in ((base, files), (head, {**files, **changes})):
        for name, text in tree.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8", newline="\n")
    repo = git_repo(tmp_path / "shop", base, head)

    def rev(ref: str) -> str:
        out = subprocess.run(
            ["git", "rev-parse", ref], cwd=repo, capture_output=True, text=True, check=True
        )
        return out.stdout.strip()

    return repo, rev("HEAD~1"), rev("HEAD")


def _shop(tmp_path: Path) -> tuple[Path, str, str]:
    price = BASE["lib/price.js"].replace("items.length", "items.length * 2")
    return _repo(tmp_path, BASE, {"lib/price.js": price})


def _deps(gh: FakeGitHub, source: Path, **over: Any) -> Deps:
    def fetch(dest: Path, job: PrJob, token: str, base: str) -> None:
        assert token == "ghs_test"  # noqa: S105
        shutil.copytree(source, dest, dirs_exist_ok=True)

    return Deps(app=lambda: gh, as_installation=lambda _t: gh, fetch=fetch, **over)  # type: ignore[arg-type,return-value]


def test_a_pr_that_reaches_code_beyond_its_diff_gets_a_check_and_a_comment(tmp_path: Path) -> None:
    repo, base, head = _shop(tmp_path)
    gh = FakeGitHub()
    gh.base = base
    job = PrJob(7, "acme", "shop", 12, base, head)
    assert run_pr(job, _deps(gh, repo), timeout_s=120) == "commented"
    assert gh.calls[0] == ("token", (7, "shop"))
    title = "Changes total in lib/price.js"
    assert ("done", ("neutral", title)) in gh.calls
    assert gh.body is not None and "GET /api/cart" in gh.body
    assert gh.body.endswith(FOOTER) and FOOTER not in gh.summary  # a check run has no reactions
    assert "router.get('/cart', (req, res) => res.json({ total: total([]) }));`" in gh.body
    assert f"https://github.com/acme/shop/blob/{head}/routes/cart.js#L4)" in gh.body
    assert not list(tmp_path.parent.glob("evident-pr-*"))  # nothing of the repo is kept


HANDLER = {
    **BASE,
    "controllers/cart.js": (
        "function show(req, res) {\n  res.json([]);\n}\nmodule.exports = { show };\n"
    ),
    "routes/cart.js": (
        "const express = require('express');\n"
        "const cart = require('../controllers/cart');\n"
        "const router = express.Router();\n"
        "router.get('/cart', cart.show);\n"
        "module.exports = router;\n"
    ),
}


def test_a_changed_handler_posts_when_its_route_is_outside_the_diff(tmp_path: Path) -> None:
    """The reviewer sees the controller, not the file that says which URL runs it."""
    changed = HANDLER["controllers/cart.js"].replace("json([])", "json([1, 2])")
    repo, base, head = _repo(tmp_path, HANDLER, {"controllers/cart.js": changed})
    gh = FakeGitHub()
    gh.base = base
    assert run_pr(PrJob(7, "acme", "shop", 12, base, head), _deps(gh, repo), 120) == "commented"
    assert gh.body is not None
    shown = _visible(gh.body)
    assert "this change reaches 1 entry point outside this PR" in shown
    assert "| `GET /api/cart` | `show` | [routes/cart.js:4](" in shown


FILLER = "".join(f"const p{i} = {i};\n" for i in range(12))
ONE_FILE = {
    "package.json": BASE["package.json"],
    "app.js": (
        "const express = require('express');\nconst app = express();\n"
        f"function show(req, res) {{\n  res.json([]);\n}}\n{FILLER}app.get('/x', show);\n"
    ),
}


def _comment_on(tmp_path: Path, files: dict[str, str], changes: dict[str, str]) -> str | None:
    repo, base, head = _repo(tmp_path, files, changes)
    gh = FakeGitHub()
    gh.base = base
    said = run_pr(PrJob(7, "acme", "shop", 12, base, head), _deps(gh, repo), 120)
    assert said == ("quiet" if gh.body is None else "commented")
    return gh.body


def test_a_route_far_from_its_changed_handler_is_named(tmp_path: Path) -> None:
    """GitHub shows three lines around a change, so the same file isn't enough."""
    edited = {"app.js": ONE_FILE["app.js"].replace("json([])", "json([1, 2])")}
    body = _comment_on(tmp_path, ONE_FILE, edited)
    assert body is not None
    assert "this change reaches 1 entry point outside this PR" in body
    assert "| `GET /x` | `show` | [app.js:18](" in body


def test_a_route_whose_long_handler_changed_far_below_is_named(tmp_path: Path) -> None:
    inline = {
        **ONE_FILE,
        "app.js": "const express = require('express');\nconst app = express();\n"
        f"app.get('/x', (req, res) => {{\n{FILLER}  res.json([]);\n}});\n",
    }
    edited = {"app.js": inline["app.js"].replace("json([])", "json([1, 2])")}
    body = _comment_on(tmp_path, inline, edited)
    assert body is not None and "only `GET /x` ([app.js:3](" in body


@pytest.mark.parametrize("gap", [0, 12])
def test_a_decorator_above_a_changed_handler_is_in_the_diff(tmp_path: Path, gap: int) -> None:
    filler = "".join(f"    a{i} = {i}\n" for i in range(gap))
    files = {
        "requirements.txt": "fastapi\n",
        "main.py": "from fastapi import FastAPI\n\napp = FastAPI()\n\n\n"
        f"@app.get('/x')\ndef show():\n{filler}    return 1\n",
    }
    edited = {"main.py": files["main.py"].replace("return 1", "return 22")}
    body = _comment_on(tmp_path, files, edited)
    assert (body is None) if not gap else (body is not None and "`GET /x`" in body)


def test_a_failed_analysis_says_so_in_the_check_and_never_comments(tmp_path: Path) -> None:
    gh = FakeGitHub()

    def broken(dest: Path, job: PrJob, token: str, base: str) -> None:
        raise RuntimeError("token ghs_test leaked?")

    deps = Deps(app=lambda: gh, as_installation=lambda _t: gh, fetch=broken)  # type: ignore[arg-type,return-value]
    assert run_pr(PrJob(7, "acme", "shop", 12, SHA_A, SHA_B), deps, 60) == "failed"
    assert ("done", ("neutral", f"{FAILED}: internal error")) in gh.calls
    assert "ghs_test" not in gh.summary  # internal errors aren't echoed
    assert gh.body is None


QUIET = {
    "query": {"risk": "MEDIUM", "riskBasis": "impact"},
    "results": [
        {
            "type": "changed",
            "id": "route:GET /a",
            "message": "route GET /a",
            "evidence": ["a.js:3"],
        },
    ],
}


IN_DIFF = Code(visible={"a.js": ((1, 6),)})


def test_nothing_beyond_the_diff_means_no_comment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("evident.service.pr.read", lambda *a: IN_DIFF)
    gh = FakeGitHub()
    deps = Deps(
        app=lambda: gh,  # type: ignore[arg-type,return-value]
        as_installation=lambda _t: gh,  # type: ignore[arg-type,return-value]
        fetch=lambda *a: None,
        analyse=lambda *a: (QUIET, frozenset()),
    )
    assert run_pr(PrJob(7, "acme", "shop", 12, SHA_A, SHA_B), deps, 60) == "quiet"
    assert gh.body is None
    assert ("done", ("neutral", "Changes GET /a")) in gh.calls


def test_an_earlier_comment_is_updated_when_its_finding_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("evident.service.pr.read", lambda *a: IN_DIFF)
    gh = FakeGitHub(comment=5)
    deps = Deps(
        app=lambda: gh,  # type: ignore[arg-type,return-value]
        as_installation=lambda _t: gh,  # type: ignore[arg-type,return-value]
        fetch=lambda *a: None,
        analyse=lambda *a: (QUIET, frozenset()),
    )
    assert run_pr(PrJob(7, "acme", "shop", 12, SHA_A, SHA_B), deps, 60) == "quiet"
    assert gh.body == NOTHING


def _helper_pr(*affected: str, unknown: str = "further") -> dict[str, Any]:
    """PR #2 on our own repo: a helper in comment.py changed, reached from inside and outside."""
    c, p = "svc/comment.py", "svc/pr.py"
    rows: list[dict[str, Any]] = [
        {
            "type": "changed",
            "id": f"sym:{c}#_plural",
            "message": "_plural",
            "evidence": [f"{c}:36-38"],
        },
        {
            "type": "unknown",
            "id": "sym:svc/worker.py#WorkerSettings",
            "message": f"WorkerSettings: {unknown}",
            "evidence": ["svc/worker.py:64"],
            "attrs": {"reason": "unknown-dependents"},
        },
    ]
    chains = {
        "render": [f"{c}:176"],
        "render.others": [f"{c}:73", f"{c}:176"],
        "run_pr": [f"{p}:175", f"{c}:176"],
    }
    for name in affected:
        file = p if name == "run_pr" else c
        rows.append(
            {
                "type": "affected",
                "id": f"sym:{file}#{name}",
                "message": name,
                "evidence": chains[name],
                "attrs": {"confidence": "high"},
            }
        )
    return {"query": {"risk": "MEDIUM", "riskBasis": "unknown"}, "results": rows}


def _visible(body: str) -> str:
    """What a reviewer sees without opening a fold."""
    while "<details>" in body:
        body = re.sub(r"<details>(?:(?!<details>).)*?</details>\n*", "", body, flags=re.S)
    return body


def test_only_callers_outside_the_changed_files_are_named() -> None:
    code = Code({"svc/pr.py:175": "c = render(diff, repo)"})
    c = render(_helper_pr("render", "render.others", "run_pr"), "acme/shop", SHA_B, code=code)
    assert c.worth
    assert c.title == "Changes _plural in svc/comment.py"
    at = f"[svc/pr.py:175](https://github.com/acme/shop/blob/{SHA_B}/svc/pr.py#L175)"
    worker = f"[svc/worker.py:64](https://github.com/acme/shop/blob/{SHA_B}/svc/worker.py#L64)"
    assert _visible(c.body) == (
        "### 🟡 MEDIUM: this change is used in 1 place outside this PR, and Evident found no "
        "entry point among them\n\n"
        "**What could break if this change is wrong**\n\n"
        "| Used by | Reached through | Line |\n| --- | --- | --- |\n"
        f"| `run_pr` | `_plural` → `render` | {at} |\n\n"
        "**How far Evident looked:** Followed imports, calls, route registrations and model use "
        "from the changed code; found no entry points; couldn't follow: what uses "
        f"`WorkerSettings` ({worker}).\n\n"
    )


def test_no_use_outside_the_pr_and_nothing_to_check_post_no_comment() -> None:
    for unknown in ("further", "no dependent found"):
        c = render(_helper_pr("render", "render.others", unknown=unknown), "acme/shop", SHA_B)
        assert not c.worth
        assert "**Check:**" not in c.body
        assert c.body.startswith("🟡 MEDIUM: Evident found nothing outside this PR that uses")
        assert "(Couldn't follow: what uses `WorkerSettings` ([svc/worker.py:64](" in c.body


def test_a_file_the_pr_changes_isnt_outside_it() -> None:
    """The analysis lists changed functions; the PR may change other lines of a file."""
    code = Code(files=frozenset({"svc/pr.py"}))
    assert not render(_helper_pr("run_pr"), "acme/shop", SHA_B, code=code).worth


def test_three_places_are_shown_and_the_rest_is_folded() -> None:
    diff = _routes("POST /checkout", "GET /orders/:id", "GET /orders")
    diff["results"] += [
        {
            "type": "affected",
            "id": f"sym:lib/{n}.js#{n}",
            "message": n,
            "evidence": [f"lib/{n}.js:9"],
            "attrs": {"confidence": sure},
        }
        for n, sure in (("near", "high"), ("unsure", "low"))
    ]
    c = render(diff, "acme/shop", SHA_B)
    shown, _, folded = c.body.partition("<details>")
    assert "this change reaches 3 entry points outside this PR" in shown
    assert _shown(shown) == ["POST /checkout", "GET /orders/:id", "GET /orders"]
    assert "<summary>Every affected function (5)</summary>" in folded
    assert "- `near`, " in folded
    assert "- `unsure` (maybe), " in folded


def test_only_unsure_uses_are_said_to_be_unsure() -> None:
    diff = _helper_pr("run_pr")
    diff["results"][-1]["attrs"]["confidence"] = "low"
    body = render(diff, "acme/shop", SHA_B).body
    assert "this change may be used in 1 place outside this PR" in body
    assert "| `run_pr` (maybe) |" in body
    assert "couldn't follow: whether the changed part runs in the 1 place marked maybe" in body


def test_code_used_too_widely_to_list_still_posts() -> None:
    """One settings object, 63 callers: the engine counts them and doesn't follow them."""
    diff = _helper_pr()
    message = "settings: 63 callers, blast radius not expanded"
    diff["results"].append(
        {"type": "hub", "id": "sym:core/config.py#settings", "message": message, "evidence": []}
    )
    c = render(diff, "acme/shop", SHA_B)
    assert c.worth
    assert (
        "It also reaches `settings`, which has 63 callers, too many for Evident to list." in c.body
    )


def test_files_evident_cant_read_alone_post_no_comment() -> None:
    files = "views/home.html, uv.lock, web/__fixtures__/a.json, pyproject.toml, b.css and 2 more"
    diff = {
        "query": {"risk": "MEDIUM", "riskBasis": "unknown"},
        "results": [
            {
                "type": "risk",
                "message": f"changed file(s) Evident doesn't read: {files}; 0/1 hunks mapped",
                "evidence": [],
                "attrs": {"rule": "low-coverage"},
            }
        ],
    }
    c = render(diff, "acme/shop", SHA_B)
    assert not c.worth
    said = c.body.split("(Couldn't follow: ")[1]
    assert said.startswith(
        "edits outside any function, `views/home.html` (not read), "
        "`uv.lock` (not read) and 3 more.)"
    )
    assert "__fixtures__" not in c.body


def _constant(*uses: tuple[str, str, str], values: tuple[str, str] | None = None) -> str:
    """The visible part when VERSION changes and each (function, file, line) uses it."""
    sid = "sym:app/__init__.py#VERSION"
    rows: list[dict[str, Any]] = [
        {"type": "changed", "id": sid, "message": "binding VERSION", "evidence": ["app/v.py:1"]}
    ]
    lines = {}
    for i, (name, file, line) in enumerate(uses, 1):
        lines[f"{file}:{i}"] = line
        rows.append(
            {
                "type": "affected",
                "id": f"sym:{file}#{name}",
                "message": name,
                "evidence": [f"{file}:{i}"],
                "attrs": {"confidence": "high"},
            }
        )
    code = Code(lines, {sid: values or ('"0.6.0"', '"0.6.1"')}, frozenset({sid}))
    diff = {"query": {"risk": "MEDIUM"}, "results": rows}
    return _visible(render(diff, "acme/shop", SHA_B, code=code).body)


def _shown(body: str) -> list[str]:
    """The first column of the table of what the change reaches, in order."""
    return re.findall(r"^\| `([^`]+)`", body.split("<details>")[0], re.M)


def test_a_constant_shows_its_old_and_new_value() -> None:
    body = _constant(("parser", "app/cli.py", "version=VERSION"))
    assert '\n\n`VERSION`: `"0.6.0"` → `"0.6.1"`\n\n' in body  # above the table, not folded
    assert "Before you approve" not in body  # nothing is decided by it


PRINTED = [
    ("to_dict", "app/a.py", '"version": VERSION,'),
    ("parser", "app/b.py", 'f"evident {VERSION}"'),
    ("say", "app/c.py", "print(VERSION)"),
    ("get", "app/d.py", "return VERSION"),
]


def test_uses_that_decide_something_come_before_uses_that_print() -> None:
    body = _constant(
        *PRINTED,
        ("load", "app/cache.py", "return graph if graph.version == VERSION else None"),
        ("submit", "app/api.py", "if store.get_graph(sha, VERSION) is not None:"),
    )
    assert _shown(body)[:2] == ["load", "submit"]
    assert (
        '- [ ] Anything cached or stored with `VERSION` `"0.6.0"` won\'t match `"0.6.1"`, '
        "so it won't be reused after this change." in body
    )
    body = _constant(*PRINTED, ("build", "app/e.py", "start(VERSION)"))
    assert _shown(body)[0] == "build" and "Before you approve" not in body


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("if retries > VERSION:", "compares against"),
        ("plan = PLANS[VERSION]", "looks something up by"),
        ("if VERSION:", "branches on"),
    ],
)
def test_the_check_says_what_the_code_does_with_the_value(line: str, said: str) -> None:
    body = _constant(("f", "app/f.py", line), values=("5", "50"))
    assert f"- [ ] This code {said} `VERSION`, now `50` instead of `5`." in body


@pytest.mark.parametrize(
    ("line", "constant", "how"),
    [
        ("if raw.get('v') != X:", True, {"compare", "branch"}),
        ("return g if g.v == X else None", True, {"compare", "branch"}),
        ("if (a) return b(X);", True, set()),
        ("while (n < X) {", True, {"compare", "branch"}),
        ("const y = X ? 1 : 2;", True, {"branch"}),
        ("cache.set(X, value)", True, {"lookup"}),
        ("os.getenv(X)", True, {"lookup"}),
        ("app.get(X, handler)", True, set()),
        ("map.set(X, value)", True, set()),
        ("for rule in X:", True, set()),
        ("[rule(x) for rule in X]", True, set()),
        ("const f = () => X", True, set()),
        ("return <X />", True, set()),
        ("items: List<X>", True, set()),
        ("print('if X == 1')", True, set()),
        ("if X_MAX == 1:", True, set()),
        ("if X(a) > 3:", False, {"compare", "branch"}),
        ("store.get(X(a))", False, set()),
    ],
)
def test_how_a_line_uses_a_name(line: str, constant: bool, how: set[str]) -> None:
    assert decides(line, "X", constant) == how


BANNED = re.compile(
    r"(?i)\b(chains?|resolved|unresolved|possibl[ey]|certain|hops?|symbols?|edges?)\b"
)
# What the founder ruled out (2026-12-31): a claim of safety, an absence, a percentage.
CLAIMS = re.compile(r"(?i)\bsafe\b|no impact|no effect|\d+(\.\d+)?\s?%")


def test_the_comment_makes_no_claim_and_uses_no_engine_words() -> None:
    bodies = [
        render(_helper_pr("run_pr"), "acme/shop", SHA_B).body,
        render(_helper_pr("render", "render.others"), "acme/shop", SHA_B).body,
        render(_routes("POST /checkout", "GET /orders"), "acme/shop", SHA_B).body,
        render(QUIET, "acme/shop", SHA_B, code=IN_DIFF).body,
    ]
    for body in bodies:
        shown = re.sub(r"\(https://[^)]+\)", "", _visible(body))
        assert not BANNED.search(shown), shown
        assert not CLAIMS.search(shown), shown
        assert "Where the change reaches" not in shown
        assert ("Couldn't follow:" in shown) or ("couldn't follow:" in shown)


def _routes(*paths: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = [
        {"type": "changed", "id": "sym:lib/a.js#f", "message": "f", "evidence": ["lib/a.js:1-3"]}
    ]
    for i, path in enumerate(paths):
        rows.append(
            {
                "type": "route",
                "id": f"route:{path}",
                "message": path,
                "evidence": [f"routes/r{i}.js:4", "lib/a.js:2"],
                "attrs": {"confidence": "high"},
            }
        )
    return {"query": {"risk": "MEDIUM", "riskBasis": "impact"}, "results": rows}


# --- the layout: one line when it's all on screen, else entry points first (2026-12-31) ----------


def test_when_everything_reached_is_on_screen_the_comment_is_one_line() -> None:
    """Case A: the route this PR edits is the only thing the change reaches."""
    visible = Code(visible={"a.js": ((1, 6),)})
    diff = {
        "query": {"risk": "MEDIUM", "riskBasis": "impact"},
        "results": [
            *QUIET["results"],
            {"type": "changed", "id": "sym:a.js#show", "message": "show", "evidence": ["a.js:3"]},
            {
                "type": "route",
                "id": "route:GET /a",
                "message": "GET /a",
                "evidence": ["a.js:3"],
                "attrs": {"confidence": "high"},
            },
        ],
    }
    c = render(diff, "acme/shop", SHA_B, code=visible)
    lines = [x for x in c.body.split("\n") if x.strip()]
    link = f"[a.js:3](https://github.com/acme/shop/blob/{SHA_B}/a.js#L3)"
    assert lines == [
        f"🟡 MEDIUM: only `GET /a` ({link}), which this PR edits, uses the changed code. "
        "Evident found nothing else it reaches. (Couldn't follow: none.)"
    ]
    assert c.inline == ()  # no notes when nothing is off screen


def test_entry_points_past_five_are_folded() -> None:
    c = render(_routes(*(f"GET /{i}" for i in range(7))), "acme/shop", SHA_B)
    shown = _visible(c.body)
    assert shown.startswith("### 🟡 MEDIUM: this change reaches 7 entry points outside this PR")
    assert len(_shown(shown)) == 5
    assert "<summary>2 more</summary>" in c.body
    assert "**How far Evident looked:** " in shown and "found no other entry points" in shown


def test_stored_data_is_an_entry_point_and_a_called_function_isnt() -> None:
    diff = _routes()
    diff["results"] += [
        {"type": "touches", "id": f"x:{k}", "message": f"{k} {n}", "evidence": [f"lib/a.js:{i}"]}
        for i, (k, n) in enumerate((("model", "Order"), ("symbol", "send"), ("envVar", "KEY")), 2)
    ]
    shown = _visible(render(diff, "acme/shop", SHA_B).body)
    assert "reaches 1 entry point outside this PR" in shown
    assert _shown(shown) == ["Order"] and "`Order` (model)" in shown
    assert "`send`" not in shown and "`KEY`" not in shown


def test_the_footer_asks_what_the_comment_did() -> None:
    assert FOOTER.endswith("- [ ] Changed what I reviewed\n- [ ] Already knew\n- [ ] False alarm")


def test_a_removed_function_still_used_is_the_thing_to_check() -> None:
    diff = {
        "query": {"risk": "HIGH", "riskBasis": "impact"},
        "results": [
            {
                "type": "risk",
                "message": "dangling-reference: legacy_fee was removed, but code still uses it",
                "evidence": ["lib/checkout.js:9"],
                "attrs": {"rule": "dangling-reference"},
            }
        ],
    }
    c = render(diff, "acme/shop", SHA_B)
    assert c.worth
    assert c.title == "Removes legacy_fee, which other code still uses"
    assert "- [ ] This code still uses `legacy_fee`, which this PR removes." in c.body
    assert "\n  - [lib/checkout.js:9](" in _visible(c.body)
    assert "| `legacy_fee` | removed, still used | 1 place |" in c.body
    assert "found no use" not in c.body


def test_a_changed_route_names_its_clients_but_posts_nothing_alone() -> None:
    c = render(QUIET, "acme/shop", SHA_B, code=IN_DIFF)
    assert c.body.startswith("🟡 MEDIUM: only `GET /a` (")
    assert not c.worth  # the diff already shows it


def test_the_table_has_eight_rows_and_cells_stay_cells() -> None:
    diff = _helper_pr("run_pr")
    for name in ("a|b", "c", "d", "e", "f", "g", "h", "i", "j"):
        row = {"type": "changed", "id": f"sym:x.py#{name}", "message": name, "evidence": ["x.py:1"]}
        diff["results"].append(row)
    full = render(diff, "acme/shop", SHA_B).body
    table = full.split("<summary>What changed</summary>")[1].split("<details>")[0]
    assert sum(x.startswith("| `") for x in table.split("\n")) == 8
    assert "<summary>2 more changed items</summary>" in full
    assert "`a\\|b`" in full


def test_the_path_follows_the_evidence_and_stays_small() -> None:
    body = render(_helper_pr("render", "run_pr"), "acme/shop", SHA_B).body
    path = body.split("<summary>Execution path</summary>")[1].split("</details>")[0]
    assert path.strip() == (
        "```mermaid\nflowchart TD\n"
        '  n1["_plural (changed)"]\n  n2["render"]\n  n3["run_pr"]\n'
        '  n1 -->|"svc/comment.py:176"| n2\n  n2 -->|"svc/pr.py:175"| n3\n```'
    )
    many = render(_routes(*(f'GET /{i}"]' for i in range(20))), "acme/shop", SHA_B).body
    path = many.split("<summary>Execution path</summary>")[1].split("</details>")[0]
    assert len(re.findall(r"(?m)^  n\d+\[", path)) <= 8
    assert 'GET /0#quot;]"]' in path  # a name can't end its label


def test_a_document_store_model_asks_for_no_migration() -> None:
    diff = {
        "query": {"risk": "MEDIUM", "riskBasis": "impact"},
        "results": [
            {"type": "changed", "id": "model:User", "message": "model User", "evidence": ["m.js:1"]}
        ],
    }
    c = render(diff, "acme/shop", SHA_B)
    assert c.worth  # it posts, even with no use outside the PR
    check = "- [ ] Whether `User` needs a migration. The model changed, and this PR has no"
    assert check in _visible(c.body)
    assert "no migration" not in render(diff, "acme/shop", SHA_B, frozenset({"model:User"})).body


def test_names_from_the_repository_cant_become_markup_or_mentions() -> None:
    diff = _helper_pr("run_pr")
    diff["results"][1]["id"] = "sym:svc/worker.py#a`b@team"
    attrs = {"rule": "unknown-path", "level": "MEDIUM"}
    message = "[MEDIUM] unknown-path: @acme/team <img src=x> [a](http://b)"
    diff["results"].append({"type": "risk", "message": message, "evidence": [], "attrs": attrs})
    code = Code({"svc/pr.py:175": "x = `@acme/team`\n# hi"})
    body = render(diff, "acme/shop", SHA_B, code=code).body
    outside = re.sub(r"`[^`\n]*`", "", body)
    assert "@acme" not in outside and "@team" not in outside
    assert not re.search(r"(?<!\\)(<img|\[a)", outside)


def test_the_code_quoted_is_read_from_the_checkout_only(tmp_path: Path) -> None:
    base, head = tmp_path / "base", tmp_path / "head"
    for root, version in ((base, "1"), (head, "1.1")):  # sizes differ, so git sees it
        root.mkdir()
        (root / "v.py").write_text(
            f'VERSION = "{version}"  # bumped\nAPI_TOKEN = "{version}"\n',
            encoding="utf-8",
        )
        (root / "use.py").write_text(
            "run(\n    VERSION, password='hunter2')\n"
            "url = 'postgres://me:hunter2@db/x'\nkey('aaaabbbbcccc1111222233')\n",
            encoding="utf-8",
        )
    (head / "new.py").write_text("LIMIT = 5\n", encoding="utf-8")
    repo = git_repo(tmp_path / "r", base, head)
    (tmp_path / "outside.py").write_text("server secret\n", encoding="utf-8")
    refs = ["use.py:1", "use.py:3", "use.py:4", "../outside.py:1", "gone.py:1", "use.py:99"]
    changed = [("v.py", "VERSION"), ("v.py", "API_TOKEN"), ("new.py", "LIMIT")]
    diff = {
        "results": [{"type": "affected", "id": "sym:use.py#f", "message": "f", "evidence": refs}]
        + [
            {"type": "changed", "id": f"sym:{f}#{n}", "message": f"binding {n}", "evidence": []}
            for f, n in changed
        ]
    }
    code = read(repo, "HEAD~1", diff)
    assert code.lines == {
        "use.py:1": 'run(VERSION, password="…")',
        "use.py:3": "url = 'postgres://…@db/x'",
        "use.py:4": 'key("…")',
    }
    assert code.values == {"sym:v.py#VERSION": ('"1"', '"1.1"'), "sym:new.py#LIMIT": (None, "5")}
    assert code.existed == {"sym:v.py#VERSION", "sym:v.py#API_TOKEN"}
    assert code.files == {"v.py", "new.py"}
    assert code.visible == {"v.py": ((1, 2),), "new.py": ((1, 1),)}


def test_a_link_in_the_repository_is_never_followed(tmp_path: Path) -> None:
    (tmp_path / "outside.py").write_text("server secret\n", encoding="utf-8")
    root = tmp_path / "r"
    root.mkdir()
    try:
        (root / "a.py").symlink_to(tmp_path / "outside.py")
    except OSError:
        pytest.skip("this system doesn't allow links")
    diff = {"results": [{"type": "affected", "id": "sym:a.py#f", "evidence": ["a.py:1"]}]}
    assert read(root, "HEAD", diff).lines == {}


def test_a_long_line_is_cut() -> None:
    line = "x" * 30 + " " + "y" * 300
    assert quoted([line], 1) == line and len(clip(line)) == 80
    assert "NAME" in clip(line + " NAME", "NAME") and len(clip(line + " NAME", "NAME")) <= 80


def test_the_comment_carries_a_marker_and_the_check_never_fails() -> None:
    from evident.service.github import GitHub

    sent: list[Any] = []

    class Http:
        def request(self, method: str, path: str, json: Any = None, headers: Any = None) -> Any:
            sent.append((method, path, json))

            class R:
                status_code, content = 200, b"[]"

                @staticmethod
                def json() -> Any:
                    return []

            return R()

    gh = GitHub("t", client=Http())  # type: ignore[arg-type]
    gh.put_comment("acme", "shop", 12, "hello")
    assert sent[-1][0] == "POST" and sent[-1][2]["body"].startswith(MARKER)
    with pytest.raises(ValueError):
        gh.finish_check("acme", "shop", 1, "failure", "x", "y")


def test_analysis_runs_in_a_child_process_with_a_deadline(tmp_path: Path) -> None:
    repo, base, head = _shop(tmp_path)
    diff, schemaless = analyse(repo, base, head, timeout_s=120)
    assert diff["query"]["base"] == base and schemaless == frozenset()


# --- a refused repository: the check names the limit and its value -----------------------------


def test_too_many_source_files_is_the_reason_in_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head = _shop(tmp_path)
    monkeypatch.setattr("evident.analyze.MAX_FILES", 2)
    gh = FakeGitHub()
    gh.base = base

    def in_process(root: Path, base: str, head: str, timeout_s: int) -> Any:
        _child(str(root), base, head, str(root.parent / "out.json"))
        return _result(root.parent / "out.json")

    deps = _deps(gh, repo, analyse=in_process)
    assert run_pr(PrJob(7, "acme", "shop", 12, base, head), deps, 60) == "failed"
    reason = "this repository has more than 2 source files, the most Evident can analyse today"
    assert ("done", ("neutral", f"{FAILED}: {reason}")) in gh.calls
    assert reason in gh.summary and gh.body is None


def test_the_childs_reason_reaches_the_parent(tmp_path: Path) -> None:
    repo, base, _ = _shop(tmp_path)
    with pytest.raises(AnalysisError, match="unknown revision"):
        analyse(repo, base, "f" * 40, timeout_s=120)


def test_a_timeout_names_the_limit(tmp_path: Path) -> None:
    repo, base, head = _shop(tmp_path)
    with pytest.raises(AnalysisError, match="longer than 0 seconds, the current limit"):
        analyse(repo, base, head, timeout_s=0)


def test_a_child_the_server_killed_names_the_memory_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit = tmp_path / "memory.max"
    limit.write_text(f"{768 * 1024 * 1024}\n", encoding="utf-8")
    monkeypatch.setattr("evident.service.pr.MEMORY_MAX", limit)
    assert "most likely" in _killed() and "768 MB" in _killed()
    limit.write_text("max\n", encoding="utf-8")
    assert "MB" not in _killed()


def test_size_is_the_head_commits_files_not_the_history(tmp_path: Path) -> None:
    repo, base, head = _shop(tmp_path)
    gh = FakeGitHub()
    gh.base = base
    gh.tree = 201 * 1024 * 1024
    job = PrJob(7, "acme", "shop", 12, base, head)
    assert run_pr(job, _deps(gh, repo), 60) == "failed"
    assert "201 MB of files" in gh.summary and "200 MB" in gh.summary
    assert ("tree", head) in gh.calls


def test_the_tree_size_adds_up_files_and_skips_submodules() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/repos/acme/shop/git/trees/{SHA_B}"
        assert request.url.params["recursive"] == "1"
        tree = [
            {"type": "tree", "path": "a"},
            {"type": "blob", "path": "a/b.js", "size": 5},
            {"type": "blob", "path": "c.js", "size": 7},
            {"type": "commit", "path": "sub"},
        ]
        return httpx.Response(200, json={"tree": tree, "truncated": False})

    client = httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(answer))
    assert GitHub("t", client).tree_bytes("acme", "shop", SHA_B) == 12


def test_a_new_method_doesnt_hide_that_its_class_is_used() -> None:
    changed = [
        {"type": "changed", "id": "sym:v.py#View", "message": "View", "evidence": ["v.py:1"]},
        {
            "type": "changed",
            "id": "sym:v.py#View.initial",
            "message": "View.initial (new)",
            "evidence": ["v.py:3"],
        },
    ]
    diff = _routes("GET /a")
    diff["results"] = changed + diff["results"][1:]
    diff["results"][-1]["evidence"] = ["urls.py:8"]
    code = Code({"urls.py:8": "router.register('a', View)"})
    body = render(diff, "acme/shop", SHA_B, code=code).body
    table = body.split("<summary>What changed</summary>")[1].split("</details>")[0]
    rows = [x for x in table.split("\n") if x.startswith("| `")]
    assert "`View` in" in rows[0] and rows[0].endswith("| 1 place |")


# --- notes on changed lines: one review that only comments ---------------------------------------


def _bot(id: int, body: str, **more: Any) -> dict[str, Any]:
    return {"id": id, "body": body, "user": {"type": "Bot"}, "path": "a.js", "line": 3, **more}


def _review_api(comments: list[dict[str, Any]], fail: int = 0) -> tuple[GitHub, list[Any]]:
    sent: list[Any] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        sent.append((request.method, request.url.path, body))
        if request.method == "GET":
            return httpx.Response(200, json=comments)
        if request.method == "POST" and fail:
            return httpx.Response(fail, json={"message": "line must be part of the diff"})
        return httpx.Response(204 if request.method == "DELETE" else 200, json={})

    client = httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(answer))
    return GitHub("t", client), sent


def _posted(sent: list[Any]) -> list[Any]:
    return [s for s in sent if s[0] == "POST"]


def test_notes_go_in_one_review_that_only_comments() -> None:
    gh, sent = _review_api([])
    gh.put_review("acme", "shop", 12, SHA_B, [Inline("a.js", 3, "Used by `GET /cart`.")])
    assert sent[0][:2] == ("GET", "/repos/acme/shop/pulls/12/comments")
    [(_, path, review)] = _posted(sent)
    assert path == "/repos/acme/shop/pulls/12/reviews"
    assert review["event"] == "COMMENT" and review["commit_id"] == SHA_B
    assert (
        review["body"].startswith(INLINE_MARKER) and "1 note on the changed lines" in review["body"]
    )
    assert review["comments"] == [
        {
            "path": "a.js",
            "line": 3,
            "side": "RIGHT",
            "body": f"{INLINE_MARKER}\nUsed by `GET /cart`.",
        }
    ]


def test_at_most_five_notes_are_posted() -> None:
    gh, sent = _review_api([])
    gh.put_review("acme", "shop", 12, SHA_B, [Inline("a.js", i, "x") for i in range(1, 9)])
    [(_, _, review)] = _posted(sent)
    assert len(review["comments"]) == MAX_NOTES == 5
    assert "5 notes" in review["body"]


def test_old_notes_go_unless_someone_replied_and_other_comments_stay() -> None:
    old = [
        _bot(1, f"{INLINE_MARKER}\nold, unanswered"),
        _bot(2, f"{INLINE_MARKER}\nx"),  # answered below, so it stays
        {"id": 3, "body": "why?", "user": {"type": "User"}, "in_reply_to_id": 2},
        {"id": 4, "body": f"{INLINE_MARKER}\npasted by a person", "user": {"type": "User"}},
        _bot(5, "another bot's note"),
    ]
    gh, sent = _review_api(old)
    gh.put_review("acme", "shop", 12, SHA_B, [Inline("a.js", 3, "x"), Inline("b.js", 1, "y")])
    deleted = [s[1] for s in sent if s[0] == "DELETE"]
    assert deleted == ["/repos/acme/shop/pulls/comments/1"]
    [(_, _, review)] = _posted(sent)
    assert [c["path"] for c in review["comments"]] == ["b.js"]  # a.js:3 "x" is still there


def test_no_notes_only_clears_the_old_ones() -> None:
    gh, sent = _review_api([_bot(1, f"{INLINE_MARKER}\nold")])
    gh.put_review("acme", "shop", 12, SHA_B, [])
    assert [s[0] for s in sent] == ["GET", "DELETE"]


def test_a_refused_review_drops_the_notes_and_says_so(caplog: pytest.LogCaptureFixture) -> None:
    gh, sent = _review_api([], fail=422)
    with caplog.at_level("WARNING", logger="evident.service.github"):
        gh.put_review("acme", "shop", 12, SHA_B, [Inline("a.js", 99, "x")])
    assert len(_posted(sent)) == 1 and "422" in caplog.text


def _quiet_deps(gh: FakeGitHub, worth: bool, monkeypatch: pytest.MonkeyPatch) -> Deps:
    from evident.service.comment import Comment

    note = Inline("a.js", 3, "x")
    made = Comment("Changes GET /a", "body", worth, "MEDIUM", (note,))
    monkeypatch.setattr("evident.service.pr.read", lambda *a: IN_DIFF)
    monkeypatch.setattr("evident.service.pr.render", lambda *a: made)
    return Deps(
        app=lambda: gh,  # type: ignore[arg-type,return-value]
        as_installation=lambda _t: gh,  # type: ignore[arg-type,return-value]
        fetch=lambda *a: None,
        analyse=lambda *a: (QUIET, frozenset()),
    )


@pytest.mark.parametrize("worth", [True, False])
def test_the_job_posts_notes_only_with_a_comment(
    worth: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh = FakeGitHub()
    want = "commented" if worth else "quiet"
    assert (
        run_pr(PrJob(7, "acme", "shop", 12, SHA_A, SHA_B), _quiet_deps(gh, worth, monkeypatch), 60)
        == want
    )
    [(_, (head, notes))] = [c for c in gh.calls if c[0] == "review"]
    assert head == SHA_B and notes == ((Inline("a.js", 3, "x"),) if worth else ())


def test_a_failed_review_changes_nothing_else(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    gh = FakeGitHub()
    gh.review_error = True
    deps = _quiet_deps(gh, True, monkeypatch)
    with caplog.at_level("WARNING", logger="evident.service.pr"):
        assert run_pr(PrJob(7, "acme", "shop", 12, SHA_A, SHA_B), deps, 60) == "commented"
    assert ("done", ("neutral", "Changes GET /a")) in gh.calls and gh.body is not None
    assert "inline notes failed" in caplog.text


def test_an_internal_error_is_logged_without_its_message(caplog: pytest.LogCaptureFixture) -> None:
    gh = FakeGitHub()

    def broken(dest: Path, job: PrJob, token: str, base: str) -> None:
        raise RuntimeError(f"token {token} leaked?")  # the frame shows this line, not the token

    deps = Deps(app=lambda: gh, as_installation=lambda _t: gh, fetch=broken)  # type: ignore[arg-type,return-value]
    with caplog.at_level("ERROR", logger="evident.service.pr"):
        assert run_pr(PrJob(7, "acme", "shop", 12, SHA_A, SHA_B), deps, 60) == "failed"
    assert "pr analysis failed for acme/shop#12: RuntimeError" in caplog.text
    assert "ghs_test" not in caplog.text
    assert not [c for c in gh.calls if c[0] == "review"]


def test_a_changed_definition_used_outside_gets_a_note_on_a_line_the_diff_shows() -> None:
    lines = {"svc/pr.py:175": "c = render(diff, repo)"}
    shown = Code(lines, visible={"svc/comment.py": ((30, 37),)})
    c = render(_helper_pr("render", "render.others", "run_pr"), "acme/shop", SHA_B, code=shown)
    [note] = c.inline
    assert (note.path, note.line) == ("svc/comment.py", 36)
    assert note.body.startswith("**`_plural` is used outside this PR in 1 place**")
    assert "- `run_pr`, [svc/pr.py:175](" in note.body and "`c = render(diff, repo)`" in note.body
    hidden = Code(lines, visible={"svc/comment.py": ((1, 10),)})
    assert not render(_helper_pr("run_pr"), "acme/shop", SHA_B, code=hidden).inline


def test_no_note_without_a_use_outside_the_pr_and_never_more_than_five() -> None:
    lone = render(_helper_pr("render", "render.others", unknown="further"), "acme/shop", SHA_B)
    assert not lone.inline
    diff = _routes(*(f"GET /r{i}" for i in range(7)))
    diff["results"] = [r for r in diff["results"] if r["type"] != "changed"]
    for i in range(7):
        diff["results"].append(
            {
                "type": "changed",
                "id": f"sym:lib/a.js#f{i}",
                "message": f"function f{i}",
                "evidence": [f"lib/a.js:{i * 10 + 1}-{i * 10 + 5}"],
            }
        )
        diff["results"][i]["evidence"] = [f"routes/r{i}.js:4", f"lib/a.js:{i * 10 + 2}"]
    code = Code(
        {f"lib/a.js:{i * 10 + 2}": f"f{i}()" for i in range(7)}, visible={"lib/a.js": ((1, 80),)}
    )
    assert len(render(diff, "acme/shop", SHA_B, code=code).inline) == 5


def test_notes_that_didnt_change_stay_and_nothing_is_posted_again() -> None:
    """A push that leaves the analysis the same sends no new notification."""
    gh, sent = _review_api([_bot(1, f"{INLINE_MARKER}\nsame")])
    gh.put_review("acme", "shop", 12, SHA_B, [Inline("a.js", 3, "same")])
    assert [s[0] for s in sent] == ["GET"]
