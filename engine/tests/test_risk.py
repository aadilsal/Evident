"""Change risk assessment: deterministic rules over the impact graph, never a model's opinion."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from evident.cli import main

from .graph_helpers import git_repo

FIXTURES = Path(__file__).parent / "fixtures" / "risk"


def _assess(
    tmp_path: Path, case: str, capsys: pytest.CaptureFixture[str], *extra: str
) -> tuple[int, dict[str, Any]]:
    repo = git_repo(tmp_path / case, FIXTURES / case / "base", FIXTURES / case / "head")
    code = main(["diff", "HEAD~1", "HEAD", "--repo", str(repo), "--json", "--no-llm", *extra])
    return code, json.loads(capsys.readouterr().out)


def _risk(out: dict[str, Any]) -> tuple[str, set[tuple[str, str]]]:
    level = out["summary"].splitlines()[0].removeprefix("Change risk assessment: ").split(".")[0]
    rules = {
        (r["attrs"]["rule"], r["attrs"]["level"]) for r in out["results"] if r["type"] == "risk"
    }
    return level, rules


def test_a_chain_that_ends_at_an_unused_function_is_not_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], cli_validator: Draft202012Validator
) -> None:
    code, out = _assess(tmp_path, "safe", capsys)
    assert not list(cli_validator.iter_errors(out))
    # `money` is used by `monthly_report`, and who calls that isn't known. It used to be LOW.
    assert _risk(out) == ("MEDIUM", {("unknown-dependents", "MEDIUM")})
    assert out["query"]["riskBasis"] == "unknown"
    assert code == 1


def test_change_behind_a_route_is_medium(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _assess(tmp_path, "api", capsys)
    assert _risk(out) == (
        "MEDIUM",
        {("public-entry-point", "MEDIUM"), ("blast-radius", "INFO")},
    )
    assert code == 1  # findings at MEDIUM or above
    rows = [r for r in out["results"] if r["type"] == "risk"]
    entry = next(r for r in rows if r["attrs"]["rule"] == "public-entry-point")
    assert "POST /orders" in entry["message"] and entry["evidence"]


def test_deleted_symbol_still_called_is_high(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, out = _assess(tmp_path, "deletion", capsys)
    level, rules = _risk(out)
    assert level == "HIGH" and ("dangling-reference", "HIGH") in rules
    dangling = next(
        r for r in out["results"] if r.get("attrs", {}).get("rule") == "dangling-reference"
    )
    assert "legacy_fee" in dangling["message"] and "app/billing.py:1" in dangling["evidence"]


def test_unknown_dispatch_is_never_low(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, out = _assess(tmp_path, "unknown", capsys)
    # it calls something it can't see, and nothing visibly calls it: both are unknowns
    assert _risk(out) == (
        "MEDIUM",
        {("unknown-path", "MEDIUM"), ("unknown-dependents", "MEDIUM")},
    )


def test_fail_on_high_raises_the_bar(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = _assess(tmp_path, "api", capsys, "--fail-on", "high")
    assert code == 0


def _input(**change: Any) -> Any:
    from evident.gitdiff import Change, FileChange
    from evident.impact import Impact, Item
    from evident.models import Graph, RepoInfo
    from evident.risk import RiskInput

    files = [FileChange(p, "modified") for p in change.pop("paths", [])]
    touches = change.pop("touches", [])
    nodes = change.pop("graph_nodes", [])
    c = Change(files, change.pop("symbols", []), change.pop("nodes", []), [], **change)
    imp = Impact(touches=[Item(i, label, kind, "high", ["a.py:1"]) for i, label, kind in touches])
    graph = Graph(RepoInfo("local", "x", "0" * 40, "2026-12-09T00:00:00Z"), nodes=list(nodes))
    return RiskInput(c, imp, graph, [])


def test_changes_it_cannot_see_cap_the_level_at_medium() -> None:
    from evident.risk import assess

    seen_little = assess(_input(hunks=10, mapped=4, unmapped=["a.py:3"]))
    assert seen_little.level == "MEDIUM"
    assert [r.rule for r in seen_little.reasons] == ["low-coverage"]
    other_language = assess(_input(unparsed_source=["svc/main.go"]))
    assert other_language.level == "MEDIUM"


def test_database_and_sensitive_services_raise_to_medium() -> None:
    from evident.risk import assess

    migration = assess(_input(paths=["prisma/migrations/2026_add_status/migration.sql"]))
    assert [(r.rule, r.level) for r in migration.reasons] == [("database-impact", "MEDIUM")]
    payments = assess(_input(touches=[("service:stripe", "Stripe", "service")]))
    assert [(r.rule, r.message) for r in payments.reasons] == [
        ("sensitive-service", "payments code path: Stripe")
    ]
    plain = assess(_input(touches=[("service:sentry", "Sentry", "service")]))
    assert plain.level == "LOW" and plain.checked


def test_a_chain_ending_at_code_nothing_uses_is_unknown_whatever_it_looks_like() -> None:
    from evident.gitdiff import Change
    from evident.impact import impact
    from evident.models import Graph, RepoInfo
    from evident.risk import RiskInput, assess

    ev = [{"file": "a.py", "startLine": 1, "endLine": 1, "sha": "0" * 40}]

    def sym(name: str, kind: str) -> dict[str, Any]:
        return {"id": f"sym:a.py#{name}", "kind": kind, "name": name, "file": "a.py",
                "line": 1, "endLine": 1, "status": "resolved"}  # fmt: skip

    def call(src: str, dst: str) -> dict[str, Any]:
        return {"type": "calls", "from": f"sym:a.py#{src}", "to": f"sym:a.py#{dst}",
                "status": "resolved", "evidence": ev}  # fmt: skip

    def level(caller: str, kind: str) -> str:
        graph = Graph(
            RepoInfo("local", "x", "0" * 40, "2026-12-09T00:00:00Z"),
            symbols=[sym("helper", "function"), sym(caller, kind)],
            relations=[call(caller, "helper")],
        )
        imp = impact(graph, ["sym:a.py#helper"])
        change = Change([], ["sym:a.py#helper"], [], [], hunks=1, mapped=1)
        return assess(RiskInput(change, imp, graph, [])).level

    assert level("Agent._chat", "method") == "MEDIUM"  # wired somewhere Evident can't see
    assert level("monthly_report", "function") == "MEDIUM"  # looking like an entry point isn't one


def test_impact_that_was_cut_short_is_never_low() -> None:
    """F-013: with callers left unfollowed, "no route is affected" would be a guess."""
    from evident.gitdiff import Change
    from evident.impact import impact
    from evident.risk import RiskInput, assess

    from .test_diff import _graph

    def rules(graph: Any) -> tuple[str, list[str]]:
        change = Change([], ["sym:a.py#target"], [], [], hunks=1, mapped=1)
        result = assess(RiskInput(change, impact(graph, change.symbols), graph, []))
        return result.level, [r.rule for r in result.reasons]

    assert rules(_graph(callers_of_target=30)) == ("MEDIUM", ["truncated-impact"])
    assert rules(_graph(callers_of_target=0, chain=6)) == ("MEDIUM", ["truncated-impact"])
    # exactly at the limit: everything was followed, to callers nothing visibly uses
    assert rules(_graph(callers_of_target=0, chain=4)) == ("MEDIUM", ["unknown-dependents"])
    assert rules(_graph(callers_of_target=25)) == ("MEDIUM", ["unknown-dependents"])
