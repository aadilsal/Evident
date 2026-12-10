"""evident diff (step 2C): changed symbols, then impact by class (docs/impact-taxonomy.md)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from evident.cli import main
from evident.impact import impact
from evident.models import Graph, RepoInfo

FIXTURE = Path(__file__).parent / "fixtures" / "diff"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True,
    )  # fmt: skip


@pytest.fixture
def two_commits(tmp_path: Path) -> Path:
    repo = tmp_path / "shop-repo"
    shutil.copytree(FIXTURE / "base", repo)
    _git(repo, "init", "-q")
    (repo / ".git" / "info" / "exclude").write_text(".evident/\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    shutil.copytree(FIXTURE / "head", repo, dirs_exist_ok=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "head")
    return repo


def _diff(repo: Path, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, dict[str, Any]]:
    code = main(["diff", *args, "--repo", str(repo), "--json", "--no-llm", "--limit", "100"])
    return code, json.loads(capsys.readouterr().out)


def test_diff_reports_changes_impact_and_unknowns_with_paths(
    two_commits: Path, cli_validator: Draft202012Validator, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _diff(two_commits, capsys, "HEAD~1", "HEAD")
    assert code == 1 and not list(cli_validator.iter_errors(out))  # HIGH: findings
    assert out["summary"].splitlines()[:3] == [
        "Change risk assessment: HIGH. Based on impact Evident found.",
        "  Change impact: 2 changed, 1 removed; affects 2 routes and 4 other symbols; "
        "touches 3; 1 unknown.",
        "  analysis coverage: change 2/2 hunks mapped, calls of changed code 2/3 resolved",
    ]
    risk = [
        (r["attrs"]["rule"], r["attrs"]["level"]) for r in out["results"] if r["type"] == "risk"
    ]
    assert risk == [
        ("dangling-reference", "HIGH"),
        ("unknown-path", "MEDIUM"),
        ("unknown-path", "MEDIUM"),
        ("startup-impact", "MEDIUM"),  # `refund_hook = make_hook()` runs when payment.py loads
        ("public-entry-point", "MEDIUM"),
        ("database-impact", "MEDIUM"),
        ("blast-radius", "INFO"),
    ]
    rows = {(r["type"], r.get("message"), tuple(r.get("evidence", []))) for r in out["results"]}
    assert {
        ("changed", "method PaymentService.process_payment", ("shop/payment.py:17-22",)),
        ("changed", "function make_hook", ("shop/plugins.py:1-2",)),
        ("removed", "legacy_fee (deleted; line is in the base version)", ("shop/plugins.py:5",)),
        # blast radius, with the evidence path from the route down to the change
        (
            "route",
            "POST /checkout  [medium]",
            ("shop/api.py:9", "shop/api.py:11", "shop/checkout.py:7"),
        ),
        ("affected", "checkout  [high]", ("shop/checkout.py:7",)),
        # reached only through an unresolved hop: low, and it names the unknown
        (
            "route",
            "POST /refund  [low, via dynamic-definition: refund_hook is made by make_hook]",
            ("shop/api.py:14", "shop/api.py:16"),
        ),
        (
            "affected",
            "checkout still calls legacy_fee  [high: now dangling]",
            ("shop/checkout.py:8",),
        ),
        ("component", "PaymentService", ("shop/payment.py:17",)),
        ("touches", "model Payment", ("shop/payment.py:20",)),
        ("touches", "symbol charge_card", ("shop/payment.py:19",)),
        (
            "unknown",
            "PaymentService.process_payment calls refund_hook  [dynamic-definition]",
            ("shop/payment.py:21",),
        ),
    } <= rows


def test_working_tree_changes_need_no_commit(
    two_commits: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payment = two_commits / "shop" / "payment.py"
    payment.write_text(
        payment.read_text(encoding="utf-8").replace("return amount > 0", "return amount >= 0"),
        encoding="utf-8",
        newline="\n",  # keep the file's line endings: only one line changes
    )
    code, out = _diff(two_commits, capsys)
    changed = [r["message"] for r in out["results"] if r["type"] == "changed"]
    assert changed == ["function validate_payment"]
    assert code == 1  # behind POST /checkout: MEDIUM


def test_diff_refuses_a_head_that_is_not_checked_out(
    two_commits: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _diff(two_commits, capsys, "HEAD~1", "HEAD~1")
    assert code == 2 and "check out HEAD~1 first" in out["error"]


def _graph(callers_of_target: int, chain: int = 0) -> Graph:
    """target <- c0..cN (fan-in), plus a call chain t <- d1 <- d2 <- ... for depth tests."""
    ev = [{"file": "a.py", "startLine": 1, "endLine": 1, "sha": "0" * 40}]
    names = [
        "target",
        *[f"c{i}" for i in range(callers_of_target)],
        *[f"d{i}" for i in range(chain)],
    ]
    symbols = [
        {"id": f"sym:a.py#{n}", "kind": "function", "name": n, "file": "a.py",
         "line": 1, "endLine": 1, "status": "resolved"}
        for n in names
    ]  # fmt: skip

    def call(src: str, dst: str) -> dict[str, Any]:
        return {"type": "calls", "from": f"sym:a.py#{src}", "to": f"sym:a.py#{dst}",
                "status": "resolved", "evidence": ev}  # fmt: skip

    rels = [call(f"c{i}", "target") for i in range(callers_of_target)]
    prev = "target"
    for i in range(chain):
        rels.append(call(f"d{i}", prev))
        prev = f"d{i}"
    return Graph(
        RepoInfo("local", "x", "0" * 40, "2026-12-09T00:00:00Z"), symbols=symbols, relations=rels
    )


def test_a_hub_is_counted_not_expanded() -> None:
    """Changing `format_date` must not flag the whole app."""
    imp = impact(_graph(callers_of_target=30), ["sym:a.py#target"])
    assert imp.hubs == {"sym:a.py#target": 30} and imp.affected == []


def test_the_walk_stops_at_the_depth_limit_and_says_so() -> None:
    imp = impact(_graph(callers_of_target=0, chain=6), ["sym:a.py#target"], depth=4)
    assert [(i.label, i.confidence) for i in imp.affected] == [
        ("d0", "high"), ("d1", "medium"), ("d2", "medium"), ("d3", "medium"),
    ]  # fmt: skip
    assert imp.cut == ["sym:a.py#d3"]


def test_test_files_are_out_of_scope_not_removed(
    two_commits: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Tests aren't analysed (labelling guide), so their functions mustn't show up as removed
    and their edits mustn't count against the change's analysis coverage."""
    tests = two_commits / "tests"
    tests.mkdir()
    (tests / "test_payment.py").write_text(
        "def test_pay():\n    assert True\n", encoding="utf-8", newline="\n"
    )
    _git(two_commits, "add", "-A")
    _git(two_commits, "commit", "-qm", "add a test")
    (tests / "test_payment.py").write_text(
        "def test_other():\n    assert 1\n", encoding="utf-8", newline="\n"
    )
    _, out = _diff(two_commits, capsys)
    assert [r for r in out["results"] if r["type"] in ("removed", "changed")] == []
    assert "out of scope (tests, bundles, skipped folders): 1 file(s)" in out["summary"]
