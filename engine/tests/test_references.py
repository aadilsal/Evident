"""references (graph schema 1.7.0) and unknown dependents: handing a function on is using it,
and changed code with no dependent Evident can find is unknown, never LOW."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from evident.cli import main

from .graph_helpers import git_repo

FIXTURE = Path(__file__).parent / "fixtures" / "by-reference"


def test_a_handler_registered_by_reference_reaches_its_route(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], cli_validator: Draft202012Validator
) -> None:
    repo = git_repo(tmp_path / "byref", FIXTURE / "base", FIXTURE / "head")
    code = main(["diff", "HEAD~1", "HEAD", "--repo", str(repo), "--json", "--no-llm"])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and not list(cli_validator.iter_errors(out))
    rows = {(r["type"], r.get("message"), tuple(r.get("evidence", []))) for r in out["results"]}

    # `app.get('/items', handlers.list)` registers `list` without calling it
    assert ("route", "GET /items  [high]", ("src/app.js:8",)) in rows

    # A singleton's method re-exported as an object isn't resolved (yet): it's an honest
    # unknown, not a silent LOW. So is an exported function nothing visibly imports: exporting
    # is exposure, not use.
    unknown = sorted(r["message"].split(":")[0] for r in out["results"] if r["type"] == "unknown")
    assert unknown == ["AuthController.user", "formatInvoice"]
    risk = {r["attrs"]["rule"] for r in out["results"] if r["type"] == "risk"}
    assert {"unknown-dependents", "public-entry-point"} <= risk
    assert out["summary"].startswith("Change risk assessment: MEDIUM.")


def test_a_local_variable_never_resolves_to_a_sibling_method(tmp_path: Path) -> None:
    """`const user = ...` inside a method isn't a reference to the class's own `user` method."""
    from evident.analyze import analyze

    (tmp_path / "package.json").write_text('{"name": "x"}', encoding="utf-8")
    (tmp_path / "c.js").write_text(
        "class C {\n  user() { return 1; }\n"
        "  load() {\n    const user = 2;\n    return user;\n  }\n}\n"
        "module.exports = C;\n",
        encoding="utf-8",
    )
    graph = analyze(str(tmp_path), use_llm=False).graph
    refs = [
        r
        for r in graph.relations or []
        if r["type"] == "references" and r.get("to") == "sym:c.js#C.user"
    ]
    assert refs == []
