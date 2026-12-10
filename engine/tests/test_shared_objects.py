"""Start-up code, module-level objects and model fields (failure log F-006, F-015 to F-019, F-021).
Made-up code for the classes, not the benchmark PRs that exposed them."""

# ruff: noqa: E501 (before/after snippets read better on one line)
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .test_generic_gaps import _diff, _ids, _repo, _write

APP = {
    "requirements.txt": "fastapi\nsqlalchemy\n",
    "shop/__init__.py": "",
    "shop/store.py": """\
LIMIT = 10


class Store:
    def __init__(self):
        self.url = "a"

    def all(self):
        return [self.url]


store = Store()


def unrelated():
    return 1
""",
    "shop/tracing.py": "def start():\n    return 1\n",
    "shop/main.py": """\
from fastapi import FastAPI

from shop.store import LIMIT, store
from shop.tracing import start

start()
app = FastAPI()


@app.get("/items")
def items():
    return store.all()


@app.get("/limit")
def limit():
    return LIMIT


@app.get("/shadow")
def shadow(store):
    return store


@app.get("/ping")
def ping():
    return 1
""",
}


def _change(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    files: dict[str, str],
    name: str,
    old: str,
    new: str,
) -> dict[str, Any]:
    repo = _repo(tmp_path / "shop-repo", files)
    assert old in files[name]
    _write(repo, {name: files[name].replace(old, new)})
    return _diff(repo, capsys)


def _rules(out: dict[str, Any]) -> set[str]:
    return {r["attrs"]["rule"] for r in out["results"] if r["type"] == "risk"}


def _conf(out: dict[str, Any], *types: str) -> dict[str, str]:
    return {r["id"]: r["attrs"]["confidence"] for r in out["results"] if r["type"] in types}


def test_a_changed_constructor_reaches_the_readers_of_the_shared_object(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, APP, "shop/store.py", '"a"', '"b"')
    # possible, not certain: which readers notice isn't known. `shadow`'s store is a parameter.
    assert _conf(out, "route") == {"route:GET /items": "low"}
    assert "startup-impact" in _rules(out)
    assert out["summary"].startswith("Change risk assessment: MEDIUM.")


def test_code_called_while_the_app_starts_is_never_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, APP, "shop/tracing.py", "return 1", "return 2")
    assert _ids(out, "route") == set()
    assert _rules(out) == {"startup-impact"}
    (reason,) = [r for r in out["results"] if r["type"] == "risk"]
    assert "shop/main.py" in reason["message"] and reason["evidence"] == ["shop/main.py:6"]


def test_a_script_outside_the_app_isnt_start_up(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {**APP, "tool.py": "def job():\n    return 1\n\n\njob()\n"}
    out = _change(tmp_path, capsys, files, "tool.py", "return 1", "return 2")
    assert _rules(out) == {"command-impact"}  # whoever runs the script notices, the app doesn't


def test_a_changed_constant_reaches_the_code_that_reads_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, APP, "shop/store.py", "LIMIT = 10", "LIMIT = 20")
    assert _conf(out, "route") == {"route:GET /limit": "high"}
    assert "low-coverage" not in _rules(out)


EXPRESS = {
    "package.json": '{"name": "x", "dependencies": {"express": "4"}}',
    "make.js": "exports.make = (fn) => (req, res) => fn(req, res);\n",
    "find.js": "exports.find = () => 1;\n",
    "tags.js": "const { make } = require('./make');\nconst { find } = require('./find');\nconst index = make((req, res) => {\n  res.json(find());\n});\nmodule.exports = { index };\n",
    "app.js": "const express = require('express');\nconst app = express();\nfunction routes(app) {\n  var tags = require('./tags');\n  app.get('/tags', tags.index);\n  app.get('/ping', (req, res) => res.json({}));\n}\nroutes(app);\n",
}


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [("find.js", "=> 1", "=> 2"), ("make.js", "fn(req, res);", "fn(req, res, 1);")],
)
def test_a_factory_made_handler_required_inside_a_function(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str
) -> None:
    """Both what the handler calls and the factory that makes it reach the route."""
    out = _change(tmp_path, capsys, EXPRESS, name, old, new)
    assert set(_conf(out, "route")) == {"route:GET /tags"}


def test_a_validator_reaches_the_class_that_lists_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = "def check(v):\n    return v\n\n\nclass Form:\n    email = dict(validators=[check])\n\n\ndef register():\n    return Form()\n"
    out = _change(tmp_path, capsys, {"forms.py": code}, "forms.py", "return v", "return v or 1")
    assert {"sym:forms.py#Form", "sym:forms.py#register"} <= _ids(out, "affected")


def test_a_method_called_through_an_attribute_holding_a_shared_object(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        "llm.py": "class Llm:\n    def call(self):\n        return 1\n\n\nllm = Llm()\n",
        "agent.py": "from llm import llm\n\n\nclass Agent:\n    def __init__(self):\n        self.llm = llm\n\n    def chat(self):\n        return self.llm.call()\n",
    }
    out = _change(tmp_path, capsys, files, "llm.py", "return 1", "return 2")
    assert "sym:agent.py#Agent.chat" in _ids(out, "affected")


MODEL = {
    "requirements.txt": "fastapi\nsqlalchemy\n",
    "models.py": """\
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String)
    age = Column(Integer)

    def label(self):
        return self.email
""",
    "main.py": """\
from fastapi import FastAPI

from models import User

app = FastAPI()


@app.get("/emails")
def emails(db):
    return [u.email for u in db.query(User).all()]


@app.get("/ids")
def ids(db):
    return [u.id for u in db.query(User).all()]


@app.post("/users")
def create(db):
    db.add(User(id=1))
""",
}


def test_a_changed_field_is_certain_only_where_it_is_named_or_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(
        tmp_path,
        capsys,
        MODEL,
        "models.py",
        "email = Column(String)",
        "email = Column(String, unique=True)",
    )
    conf = _conf(out, "route")
    assert conf["route:GET /emails"] == "high"
    assert conf["route:GET /ids"] == "low"
    assert conf.get("route:POST /users") == "high"


@pytest.mark.parametrize(
    ("old", "new"),
    [('"users"', '"people"'), ("class User(Base):", "class User(Base, object):")],
)
def test_changing_the_model_itself_affects_every_reader(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], old: str, new: str
) -> None:
    conf = _conf(_change(tmp_path, capsys, MODEL, "models.py", old, new), "route")
    assert conf["route:GET /emails"] == conf["route:GET /ids"] == "high"


def test_a_new_method_on_a_model_affects_nobody(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(
        tmp_path,
        capsys,
        MODEL,
        "models.py",
        "        return self.email\n",
        "        return self.email\n\n    @property\n    def adult(self):\n        return self.age > 17\n",
    )
    assert _ids(out, "changed") == {"sym:models.py#User.adult"}
    assert _ids(out, "route") == set()


def test_importing_the_same_name_from_another_module_changes_its_users(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No function's code changes, and every function that uses the name behaves differently."""
    files = {
        "requirements.txt": "fastapi\n",
        "old.py": "def price():\n    return 1\n",
        "new.py": "def price():\n    return 2\n",
        "main.py": 'from fastapi import FastAPI\n\nfrom old import price\n\napp = FastAPI()\n\n\n@app.get("/price")\ndef show():\n    return price()\n\n\n@app.get("/ping")\ndef ping():\n    return 1\n',
    }
    out = _change(tmp_path, capsys, files, "main.py", "from old import", "from new import")
    assert "sym:main.py#show" in _ids(out, "changed")
    assert _ids(out, "route") == {"route:GET /price"}


def test_rewriting_import_paths_is_low(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    old = "import {\n  a,\n  b,\n} from '../lib/util';\n\nexport function go() {\n  return a() + b();\n}\n"
    files = {
        "lib/util.ts": "export const a = () => 1;\nexport const b = () => 2;\n",
        "src/x.ts": old,
    }
    out = _change(
        tmp_path, capsys, files, "src/x.ts", old[:40], "import { a, b } from './../lib/util';"
    )
    assert out["summary"].startswith("Change risk assessment: LOW.")


def test_code_that_only_registers_a_handler_isnt_affected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, EXPRESS, "find.js", "=> 1", "=> 2")
    assert "sym:app.js#routes" not in _ids(out, "affected")
