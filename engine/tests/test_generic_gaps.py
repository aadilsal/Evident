"""Failure classes F-007, F-009, F-010 and F-011 (benchmark/failure-log.yaml), as classes: the
code here is made up, not taken from the benchmark PRs that exposed them."""

# ruff: noqa: E501 (before/after snippets read better on one line)
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from evident.cli import main
from evident.formatting import formatting_hunks, tokens
from evident.gitdiff import file_changes


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True,
    )  # fmt: skip


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, body in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(body, encoding="utf-8", newline="\n")


def _repo(path: Path, files: dict[str, str]) -> Path:
    path.mkdir()
    _write(path, files)
    _git(path, "init", "-q")
    (path / ".git" / "info" / "exclude").write_text(".evident/\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-qm", "base")
    return path


def _diff(repo: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    main(["diff", "--repo", str(repo), "--json", "--no-llm", "--limit", "200"])
    out: dict[str, Any] = json.loads(capsys.readouterr().out)
    return out


def _ids(out: dict[str, Any], *types: str) -> set[str]:
    return {r["id"] for r in out["results"] if r["type"] in types and r.get("id")}


# --- F-011: every line a relation happens on ---------------------------------------------------

GUARD = (
    "function guard(opts) {\n  return (req, res, next) => next(opts);\n}\nmodule.exports = guard;\n"
)
PATHS = ("a", "b", "c", "d", "e")


def test_every_route_that_calls_a_changed_middleware_factory_is_affected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    routes = "".join(f"app.get('/{p}', guard(1), (req, res) => res.json({{}}));\n" for p in PATHS)
    repo = _repo(
        tmp_path / "guarded",
        {
            "package.json": '{"name": "x", "dependencies": {"express": "4"}}',
            "guard.js": GUARD,
            "app.js": "const express = require('express');\nconst guard = require('./guard');\n"
            "const app = express();\n" + routes + "app.get('/open', (req, res) => res.json({}));\n",
        },
    )
    _write(repo, {"guard.js": GUARD.replace("next(opts)", "next(opts || null)")})
    assert _ids(_diff(repo, capsys), "route") == {f"route:GET /{p}" for p in PATHS}


def test_a_multi_line_registration_counts_up_to_its_handler(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every line of `app.post(...)` registers, but a call inside an inline handler doesn't.
    And evidence keeps the whole file name, hyphens included (F-014)."""
    app = (
        "const express = require('express');@@const guard = require('./guard');@@"
        "const { named } = require('./handlers');@@const app = express();@@"
        "app.post(@@  '/named',@@  guard(1),@@  named@@);@@"
        "app.post(@@  '/inline',@@  (req, res) => {@@    guard(2);@@    res.json({});@@  }@@);@@"
    ).replace("@@", "\n")
    repo = _repo(
        tmp_path / "multi",
        {
            "package.json": '{"name": "x", "dependencies": {"express": "4"}}',
            "guard.js": GUARD,
            "handlers.js": "exports.named = (req, res) => res.json({});\n",
            "my-app.js": app,
        },
    )
    _write(repo, {"guard.js": GUARD.replace("next(opts)", "next(opts || null)")})
    out = _diff(repo, capsys)
    routes = {r["id"]: r["evidence"] for r in out["results"] if r["type"] == "route"}
    assert routes["route:POST /named"] == ["my-app.js:5", "my-app.js:7"]


# --- F-007: a nested function called by the function around it ---------------------------------

NESTED = """\
def helper():
    return 0


def outer(flag, helper_arg):
    def inner(x):
        return x + 1

    def uses_sibling(y):
        return inner(y)

    return uses_sibling(flag)


def shadowed(inner):
    return inner(1)


def entry():
    return outer(1, 2)
"""


def test_a_nested_function_is_used_by_the_function_around_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path / "nested", {"app.py": NESTED})
    _write(repo, {"app.py": NESTED.replace("x + 1", "x + 2")})
    out = _diff(repo, capsys)
    # not `shadowed`: its `inner` is a parameter
    assert _ids(out, "affected") == {
        "sym:app.py#outer.uses_sibling",
        "sym:app.py#outer",
        "sym:app.py#entry",
    }
    assert _ids(out, "unknown") == {"sym:app.py#entry"}  # where the chain ends, unused


# --- F-009: typing.overload --------------------------------------------------------------------

OVERLOADED = """\
from typing import overload


class Client:
    @overload
    def call(self, x: int) -> int: ...

    @overload
    def call(self, x: str) -> str: ...

    def call(self, x):
        return self._send(x)

    def _send(self, x):
        return x


client = Client()


def job():
    return client.call(1)
"""


@pytest.mark.parametrize(
    ("old", "new", "changed"),
    [
        ("        return x\n", "        return (x, 1)[0]\n", "Client._send"),
        ("x: str) -> str", "x: bytes) -> str", "Client.call"),  # a stub is part of the method
    ],
)
def test_overload_stubs_and_their_implementation_are_one_symbol(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], old: str, new: str, changed: str
) -> None:
    repo = _repo(tmp_path / "overload", {"app.py": OVERLOADED})
    _write(repo, {"app.py": OVERLOADED.replace(old, new)})
    out = _diff(repo, capsys)
    assert _ids(out, "changed") == {f"sym:app.py#{changed}"}
    assert "sym:app.py#job" in _ids(out, "affected")
    assert not any("@L" in i for i in _ids(out, "changed", "affected", "unknown"))


# --- F-010: formatting -------------------------------------------------------------------------

SAME = {
    "spaces": (
        "a.js",
        "class A {\n  go(a, b) { return a; }\n}\n",
        "class A {\n  go (a,b) { return a; }\n}\n",
    ),
    "formatter": (
        "a.js",
        'const f = (a) => call("x", a)\n',
        "const f = (a) =>\n  call(\n    'x',\n    a,\n  );\n",
    ),
    "comment": ("a.py", "def f():\n    return 1\n", "def f():\n    # why\n    return 1  # one\n"),
    "python wrap": ("a.py", "x = f(a, b)\n", "x = f(\n    a,\n    b,\n)\n"),
}
DIFFERENT = {
    "python indent": ("a.py", "if a:\n    b()\nc()\n", "if a:\n    b()\n    c()\n"),
    "python else": ("a.py", "if a:\n    if b:\n        c()\n    else:\n        d()\n",
                    "if a:\n    if b:\n        c()\nelse:\n        d()\n"),
    "tuple": ("a.py", "x = (1)\n", "x = (1,)\n"),
    "tuple index": ("a.py", "y = x[1]\n", "y = x[1,]\n"),
    "space in a string": ("a.js", "const a = 'a b';\n", "const a = 'a  b';\n"),
    "line in a string": ("a.py", 'x = """a\nb"""\n', 'x = """a\n\nb"""\n'),
    "template": ("a.js", "const a = `a\n  b`;\n", "const a = `a\n    b`;\n"),
    "return newline": ("a.js", "function f() {\n  return g();\n}\n", "function f() {\n  return\n  g();\n}\n"),
    "commented out": ("a.js", "a();\nb();\nc();\n", "a();\n/*\nb();\n*/\nc();\n"),
    "array hole": ("a.js", "const a = [1,];\n", "const a = [1,,];\n"),
    "empty loop body": ("a.js", "while (a()) b();\n", "while (a()); b();\n"),
    "does not parse": ("a.js", "f(;\n", "f( ;\n"),
}  # fmt: skip


@pytest.mark.parametrize("case", [*SAME, *DIFFERENT])
def test_formatting_is_judged_on_syntax_not_whitespace(tmp_path: Path, case: str) -> None:
    name, old, new = {**SAME, **DIFFERENT}[case]
    repo = _repo(tmp_path / "fmt", {name: old})
    _write(repo, {name: new})
    (change,) = file_changes(repo, "HEAD", None)
    found = formatting_hunks(tokens(name, old), tokens(name, new), change.hunks)
    assert (len(found) == len(change.hunks)) is (case in SAME)


def test_running_a_formatter_is_low_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing in this class has a visible caller, so as a change it would be MEDIUM."""
    repo = _repo(
        tmp_path / "lint",
        {"a.js": "class A {\n  go(a) { return a; }\n}\nmodule.exports = new A();\n"},
    )
    _write(repo, {"a.js": "class A {\n  go (a) { return a; }\n}\nmodule.exports = new A();\n"})
    out = _diff(repo, capsys)
    assert out["summary"].startswith("Change risk assessment: LOW.")
    assert "formatting, comments or types only: 1 of 1 hunks" in out["summary"]
    assert _ids(out, "changed") == set()


def test_a_real_change_next_to_formatting_is_still_a_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = "class A {\n  go(a) { return a; }\n\n  stop(a) { return a; }\n}\nmodule.exports = new A();\n"
    repo = _repo(tmp_path / "mixed", {"a.js": old})
    _write(
        repo,
        {
            "a.js": old.replace("go(a)", "go (a)").replace(
                "stop(a) { return a", "stop(a) { return !a"
            )
        },
    )
    out = _diff(repo, capsys)
    assert out["summary"].startswith("Change risk assessment: MEDIUM.")
    assert _ids(out, "changed") == {"sym:a.js#A.stop"}


# --- F-012: editing every line of a definition doesn't make it new -----------------------------


def test_an_edited_one_line_method_is_not_new(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """New symbols are expected to have no callers; an edited one with none is an unknown."""
    old = "class A {\n  stop(a) { return a; }\n}\nmodule.exports = new A();\n"
    repo = _repo(tmp_path / "oneline", {"a.js": old})
    _write(repo, {"a.js": old.replace("return a; }", "return !a; }\n  extra() { return 1; }")})
    out = _diff(repo, capsys)
    changed = {r["message"] for r in out["results"] if r["type"] == "changed"}
    assert changed == {"method A.stop", "method A.extra (new)"}
    assert _ids(out, "unknown") == {"sym:a.js#A.stop"}
    assert out["summary"].startswith("Change risk assessment: MEDIUM.")


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("conf.py", "TIMEOUT = 5\n", "TIMEOUT = 50\n"),
        ("conf.js", "export const TIMEOUT = 5;\n", "export const TIMEOUT = 50;\n"),
    ],
)
def test_an_edited_constant_is_not_new(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str
) -> None:
    """It was LOW, as "new code nothing uses yet" (found on PR #18, our own version bump)."""
    repo = _repo(tmp_path / "const", {name: old})
    _write(repo, {name: new + ("EXTRA = 1\n" if name.endswith("py") else "const EXTRA = 1;\n")})
    out = _diff(repo, capsys)
    changed = {r["message"] for r in out["results"] if r["type"] == "changed"}
    assert changed == {"binding TIMEOUT", "binding EXTRA (new)"}
    assert _ids(out, "unknown") == {f"sym:{name}#TIMEOUT"}
    assert out["summary"].startswith("Change risk assessment: MEDIUM.")
