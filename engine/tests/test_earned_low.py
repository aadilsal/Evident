"""A LOW must be earned (ADR-0016): no dependency found isn't proof of no dependency.

The first three tests are the acceptance cases of Sprint 2.5, one per silent LOW class: public
API, launch command, dropped relationship. Made-up code, not the PRs that exposed them."""

# ruff: noqa: E501 (before/after snippets read better on one line)
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from .test_generic_gaps import _diff, _git, _ids, _repo, _write
from .test_shared_objects import _change, _conf, _rules


def _level(out: dict[str, Any]) -> tuple[str, str]:
    return str(out["query"]["risk"]), str(out["query"]["riskBasis"])


def _reason(out: dict[str, Any], rule: str) -> dict[str, Any]:
    hit: dict[str, Any]
    (hit,) = [r for r in out["results"] if r["type"] == "risk" and r["attrs"]["rule"] == rule]
    return hit


LIBRARY = {
    "package.json": json.dumps(
        {
            "name": "tiny-charts",
            "main": "./dist/index.js",
            "exports": {".": "./dist/index.js"},
            "peerDependencies": {"react": "18"},
        }
    ),
    "src/index.ts": "export { default as Bar } from './Bar';\nexport * from './scale';\n",
    "src/Bar.tsx": "import { memo } from 'react';\nfunction Bar({ size }) {\n  return <div style={{ width: size }} />;\n}\nexport default memo(Bar);\n",
    "src/scale.ts": "export function scale(x) {\n  return x * 2;\n}\n",
    "src/debug.ts": "export function dump(x) {\n  return String(x);\n}\n",
}


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [("src/Bar.tsx", "width: size", "height: size"), ("src/scale.ts", "x * 2", "x * 3")],
)
def test_acceptance_a_published_component_names_its_outside_users(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str
) -> None:
    out = _change(tmp_path, capsys, LIBRARY, name, old, new)
    assert _level(out) == ("MEDIUM", "impact")
    assert "tiny-charts" in _reason(out, "external-users")["message"]
    assert _ids(out, "external") == {"package:tiny-charts"}  # the package, never made-up users
    assert _ids(out, "route", "affected") == set()


def test_code_the_package_doesnt_export_has_unknown_users(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, LIBRARY, "src/debug.ts", "String(x)", "`${x}`")
    assert _level(out) == ("MEDIUM", "unknown")
    assert _rules(out) == {"unknown-dependents"}


TOOL = {
    "package.json": json.dumps(
        {"name": "x", "private": True, "scripts": {"seed": "tsx scripts/seed.ts", "test": "vitest"}}
    ),
    "scripts/seed.ts": "import { fill } from '../lib/fill';\nfill();\n",
    "lib/fill.ts": "export function fill() {\n  return 1;\n}\n",
}
CLI = {
    "pyproject.toml": '[project]\nname = "app"\nversion = "1"\n[project.scripts]\nsync-all = "jobs.run:main"\n',
    "jobs/__init__.py": "",
    "jobs/run.py": "from jobs.work import step\n\n\ndef main():\n    step()\n",
    "jobs/work.py": "def step():\n    return 1\n",
}


@pytest.mark.parametrize(
    ("files", "name", "command"),
    [(TOOL, "lib/fill.ts", "npm run seed"), (CLI, "jobs/work.py", "sync-all")],
)
def test_acceptance_a_launch_command_is_an_end_of_the_chain(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    files: dict[str, str],
    name: str,
    command: str,
) -> None:
    out = _change(tmp_path, capsys, files, name, "return 1", "return 2")
    assert _level(out) == ("MEDIUM", "impact")
    assert _rules(out) == {"command-impact"}
    assert _ids(out, "command") == {f"command:{command}"}


def test_changing_the_launch_file_itself_is_never_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {**CLI, "Dockerfile": "FROM python\nCMD python -m jobs.run\n"}
    out = _change(tmp_path, capsys, files, "Dockerfile", "-m jobs.run", "-m jobs.work")
    assert _level(out)[0] == "MEDIUM" and _rules(out) == {"launch-config"}


DROPPED = {
    "requirements.txt": "fastapi\n",
    "mail.py": "class Mailer:\n    def deliver(self, to):\n        return to\n",
    "main.py": 'from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.post("/invite")\ndef invite(request):\n    mailer = request.app.state.mailer\n    return mailer.deliver("x")\n',
}


def test_acceptance_a_call_that_cant_be_resolved_is_reported_not_dropped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing says what `mailer` is. It may be the Mailer that changed: possible, low, and the
    reason says which call."""
    out = _change(tmp_path, capsys, DROPPED, "mail.py", "return to", "return [to]")
    assert _level(out)[0] == "MEDIUM"
    assert _conf(out, "route") == {"route:POST /invite": "low"}
    (route,) = [r for r in out["results"] if r["type"] == "route"]
    assert "unknown-receiver: mailer.deliver()" in route["attrs"]["reason"]


def test_a_call_on_a_package_object_isnt_a_possible_caller(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        **DROPPED,
        "requirements.txt": "fastapi\nsendgrid\n",
        "main.py": 'from fastapi import FastAPI\nfrom sendgrid import Client\n\napp = FastAPI()\n\n\n@app.post("/invite")\ndef invite():\n    mailer = Client()\n    return mailer.deliver("x")\n',
    }
    out = _change(tmp_path, capsys, files, "mail.py", "return to", "return [to]")
    assert _ids(out, "route") == set()


def test_a_method_a_subclass_replaces_may_run_from_the_base_class(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        "requirements.txt": "flask\n",
        "jobs.py": "class Job:\n    def run(self):\n        return self.parse()\n\n    def parse(self):\n        return 0\n\n\nclass CsvJob(Job):\n    def parse(self):\n        return 1\n",
    }
    out = _change(tmp_path, capsys, files, "jobs.py", "return 1", "return 2")
    assert _conf(out, "affected") == {"sym:jobs.py#Job.run": "low"}


# --- what earns a LOW, and what doesn't ---------------------------------------------------------

PLAIN = {
    "requirements.txt": "fastapi\n",
    "a.py": 'def used():\n    """Old words."""\n    return 1\n\n\ndef caller():\n    return used()\n',
    "ring.py": "def ping(n):\n    return pong(n)\n\n\ndef pong(n):\n    return ping(n)\n",
    "ui.ts": "export interface Row {\n  id: string;\n}\nexport const size = 1;\n",
    "settings.json": '{"limit": 1}\n',
    "README.md": "hi\n",
}


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("a.py", "Old words.", "New words."),
        ("a.py", "def caller", "def brand_new():\n    return 5\n\n\ndef caller"),
        ("ui.ts", "id: string;", "id: string;\n  name: string;"),
        ("README.md", "hi", "hello"),
    ],
)
def test_changes_that_run_nothing_different_are_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str
) -> None:
    out = _change(tmp_path, capsys, PLAIN, name, old, new)
    assert _level(out) == ("LOW", "none"), out["summary"]


@pytest.mark.parametrize(
    ("name", "old", "new", "rule"),
    [
        ("a.py", "return 1", "return 2", "unknown-dependents"),  # ends at a function nobody calls
        ("ring.py", "return pong(n)", "return pong(n - 1)", "unknown-dependents"),  # no end at all
        ("settings.json", "1", "2", "low-coverage"),  # changed and not read
    ],
)
def test_changes_whose_reach_isnt_established_are_not_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str, rule: str
) -> None:
    out = _change(tmp_path, capsys, PLAIN, name, old, new)
    assert _level(out) == ("MEDIUM", "unknown")
    assert _rules(out) == {rule}
    reached = [x for x in out["results"] if x["type"] == "affected"]
    said = "Evident found code this reaches" if reached else "found no certain impact"
    assert said in out["summary"].splitlines()[0]
    assert bool(reached) == (name != "settings.json")


def test_the_summary_doesnt_deny_the_impact_listed_under_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """PR #3 on our own repo: "no certain impact" above three affected functions."""
    files = {
        "requirements.txt": "flask\n",
        "a.py": "def inner():\n    return 1\n\n\ndef outer():\n    return inner()\n",
    }
    out = _change(tmp_path, capsys, files, "a.py", "return 1", "return 2")
    assert _level(out) == ("MEDIUM", "unknown")
    assert _ids(out, "affected") == {"sym:a.py#outer"}
    first = out["summary"].splitlines()[0]
    assert "no certain impact" not in first
    assert "Evident found code this reaches" in first and "couldn't verify" in first


def test_one_unmapped_hunk_among_many_is_enough_to_lose_the_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    words = "".join(f"def f{i}():\n    # note {i}\n    return {i}\n\n\n" for i in range(20))
    files = {"requirements.txt": "flask\n", "m.py": words + "if True:\n    print(1)\n"}
    changed = words.replace("# note", "# remark") + "if True:\n    print(2)\n"
    out = _change(tmp_path, capsys, files, "m.py", files["m.py"], changed)
    assert _level(out)[0] == "MEDIUM" and _rules(out) == {"low-coverage"}


def test_deleting_code_with_no_visible_use_is_unknown_unless_it_was_private(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        "package.json": '{"name": "x", "private": true}',
        "a.ts": "export function shown() {\n  return 1;\n}\nfunction own() {\n  return 2;\n}\n",
    }
    (tmp_path / "s").mkdir()
    own = "function own() {\n  return 2;\n}\n"
    out = _change(tmp_path / "s", capsys, files, "a.ts", own, "")
    assert _level(out) == ("LOW", "none"), out["summary"]
    (tmp_path / "t").mkdir()
    gone = "export function shown() {\n  return 1;\n}\n"
    out = _change(tmp_path / "t", capsys, files, "a.ts", gone, "")
    assert _rules(out) == {"unknown-dependents"}


def test_deleting_a_method_doesnt_change_its_neighbours(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = "class A:\n    def one(self):\n        return 1\n\n    def two(self):\n        return 2\n\n    def three(self):\n        return 3\n"
    files = {"requirements.txt": "flask\n", "m.py": body}
    out = _change(
        tmp_path, capsys, files, "m.py", "    def two(self):\n        return 2\n\n", ""
    )  # fmt: skip
    assert "sym:m.py#A.one" not in _ids(out, "changed")


def test_deleting_the_last_line_of_a_function_changes_that_function(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        "requirements.txt": "flask\n",
        "m.py": "def a():\n    x = 1\n    print(x)\n\n\nB = 1\n",
    }
    out = _change(tmp_path, capsys, files, "m.py", "    print(x)\n", "")
    assert _ids(out, "changed") == {"sym:m.py#a"}


# --- React: definitions, rendering, wrappers, pages --------------------------------------------

REACT = {
    "package.json": '{"name": "x", "private": true, "dependencies": {"next": "15", "react": "19"}}',
    "app/page.tsx": "import Panel from '../ui/Panel';\nimport { Chart } from '../ui/lazy';\nexport default function Home() {\n  return (\n    <main>\n      <Panel />\n      <Chart />\n    </main>\n  );\n}\n",
    "app/about/page.tsx": "import { title } from '../../ui/meta';\nexport function generateMetadata() {\n  return { title: title() };\n}\nexport default function About() {\n  return <p>hi</p>;\n}\n",
    "ui/meta.ts": "export function title() {\n  return 'a';\n}\n",
    "ui/Panel.tsx": "import { memo } from 'react';\nimport { Row } from './Row';\nfunction Panel() {\n  return <Row />;\n}\nexport default memo(Panel);\n",
    "ui/Row.tsx": "import { onSave } from './save';\nexport const Row = () => <button onClick={onSave}>row</button>;\n",
    "ui/save.ts": "export function onSave() {\n  return 1;\n}\n",
    "ui/lazy.ts": "import dynamic from 'next/dynamic';\nexport const Chart = dynamic(() => import('./Chart').then((m) => m.Chart));\n",
    "ui/Chart.tsx": "export function Chart() {\n  return <svg />;\n}\n",
}


@pytest.mark.parametrize(
    ("name", "old", "new", "route"),
    [
        ("ui/Row.tsx", ">row<", ">line<", "route:GET /"),  # through a memo() default export
        ("ui/save.ts", "return 1", "return 2", "route:GET /"),  # handed over as a prop
        ("ui/Chart.tsx", "<svg />", "<canvas />", "route:GET /"),  # loaded lazily
        ("ui/meta.ts", "'a'", "'b'", "route:GET /about"),  # Next.js calls generateMetadata
    ],
)
def test_a_component_reaches_the_pages_that_render_it(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    old: str,
    new: str,
    route: str,
) -> None:
    out = _change(tmp_path, capsys, REACT, name, old, new)
    conf = _conf(out, "route")
    assert set(conf) == {route} and conf[route] != "low"


# --- other relationships ------------------------------------------------------------------------


def test_relationships_that_used_to_be_dropped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Either arm of a condition, an object built in place, and a decorator."""
    files = {
        "requirements.txt": "fastapi\n",
        "core.py": "def left():\n    return 1\n\n\ndef right():\n    return 1\n\n\nclass Report:\n    def build(self):\n        return 1\n\n\ndef audited(fn):\n    return fn\n",
        "main.py": 'from fastapi import FastAPI\n\nfrom core import Report, audited, left, right\n\napp = FastAPI()\n\n\n@app.get("/pick")\ndef pick(a: bool):\n    chosen = left if a else right\n    return chosen()\n\n\n@app.get("/report")\ndef report():\n    return Report().build()\n\n\n@app.get("/audited")\n@audited\ndef watched():\n    return 1\n',
    }
    for i, (old, new, route) in enumerate(
        [
            ("def right():\n    return 1", "def right():\n    return 2", "route:GET /pick"),
            ("def build(self):\n        return 1", "def build(self):\n        return 2", "route:GET /report"),
            ("return fn", "return lambda: fn()", "route:GET /audited"),
        ]
    ):  # fmt: skip
        (tmp_path / str(i)).mkdir()
        out = _change(tmp_path / str(i), capsys, files, "core.py", old, new)
        assert set(_conf(out, "route")) == {route}


HOLDER = {
    "package.json": '{"name": "x", "dependencies": {"express": "4"}}',
    "control.js": "class Control {\n  list(req, res) {\n    res.json(1);\n  }\n  static getInstance() {\n    return new Control();\n  }\n}\nmodule.exports = Control;\n",
    "auth.js": "const control = require('./control').getInstance();\nmodule.exports = { list: control.list };\n",
    "store.js": "function get() {\n  return 1;\n}\nconst plain = { get };\nif (process.env.SQL) {\n  module.exports = require('./sql');\n} else {\n  module.exports = plain;\n}\n",
    "inline.js": "exports.value = () => 1;\n",
    "log.js": "module.exports = function log(req, res, next) {\n  next();\n};\n",
    "app.js": "const express = require('express');\nconst auth = require('./auth');\nconst store = require('./store');\nconst log = require('./log');\nconst app = express();\napp.get('/list', auth.list);\napp.get('/value', (req, res) => res.json(store.get()));\napp.get('/inline', (req, res) => res.json(require('./inline').value()));\napp.use(log);\napp.get('/late', (req, res) => res.json(1));\n",
}


@pytest.mark.parametrize(
    ("name", "old", "new", "route"),
    [
        ("control.js", "res.json(1)", "res.json(2)", "route:GET /list"),
        ("inline.js", "=> 1", "=> 2", "route:GET /inline"),  # required where it's called
        ("store.js", "return 1", "return 2", "route:GET /value"),
        ("log.js", "next();", "next(1);", "route:GET /late"),  # a guard of what follows it
    ],
)
def test_functions_held_by_objects_and_middleware_reach_their_routes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    old: str,
    new: str,
    route: str,
) -> None:
    conf = _conf(_change(tmp_path, capsys, HOLDER, name, old, new), "route")
    assert set(conf) == {route}
    # A guard certainly runs first. Whether the route notices isn't certain.
    assert (conf[route] == "low") == (name == "log.js")


def test_path_aliases_from_package_json_are_first_party(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Read as a package, the import would be dropped without a word."""
    app = "const express = require('express');\nconst { find } = require('NAME');\nconst app = express();\napp.get('/f', (req, res) => res.json(find()));\n"
    cases: list[tuple[str, dict[str, Any], str]] = [
        ("x", {"_moduleAliases": {"@app": "./src"}}, "@app/find"),
        ("y", {"imports": {"#lib/*": "./src/*.js"}}, "#lib/find"),
    ]
    for folder, extra, name in cases:
        files = {
            "package.json": json.dumps({"name": "x", "dependencies": {"express": "4"}} | extra),
            "app.js": app.replace("NAME", name),
            "src/find.js": "exports.find = () => 1;\n",
        }
        (tmp_path / folder).mkdir()
        out = _change(tmp_path / folder, capsys, files, "src/find.js", "=> 1", "=> 2")
        assert _conf(out, "route") == {"route:GET /f": "high"}


# --- removed routes -----------------------------------------------------------------------------

API = "const express = require('express');\nconst app = express();\napp.get('/users/:id', (req, res) => res.json({}));\napp.delete('/users/:id', (req, res) => res.json({}));\napp.listen(1);\n"


def test_a_removed_route_is_reported_with_its_base_evidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {"package.json": '{"name": "x", "dependencies": {"express": "4"}}', "app.js": API}
    gone = "app.delete('/users/:id', (req, res) => res.json({}));\n"
    out = _change(tmp_path, capsys, files, "app.js", gone, "")
    assert _level(out) == ("HIGH", "impact")
    (row,) = [r for r in out["results"] if r["type"] == "removed" and r.get("id")]
    assert row["id"] == "route:DELETE /users/:id" and row["evidence"][0].startswith("app.js:4")
    assert (row["attrs"]["method"], row["attrs"]["path"]) == ("DELETE", "/users/:id")
    assert "route:DELETE /users/:id" not in _ids(out, "route")  # removed isn't affected


def test_renaming_a_path_parameter_removes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {"package.json": '{"name": "x", "dependencies": {"express": "4"}}', "app.js": API}
    repo = _repo(tmp_path / "params", files)
    _write(repo, {"app.js": API.replace(":id", ":user")})
    assert "removed-route" not in _rules(_diff(repo, capsys))


def test_a_route_whose_file_was_deleted_is_removed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path / "pages", REACT)
    (repo / "app/about/page.tsx").unlink()
    _git(repo, "add", "-A")
    out = _diff(repo, capsys)
    assert "GET /about" in _reason(out, "removed-route")["message"]
