"""Analysis coverage (ADR-0011): counts of what the engine resolved, and why the rest wasn't."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from evident.coverage import MAX_ITEMS, _Category, lines, ratio
from evident.models import Graph, RepoInfo
from evident.repo import MAX_FILE_BYTES

from .graph_helpers import analyse_fixture

FIXTURE = Path(__file__).parent / "fixtures" / "coverage"
SHA = "0" * 40


@pytest.fixture
def coverage_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "coverage"
    shutil.copytree(FIXTURE, repo)
    return repo


def test_every_unresolved_item_says_why_and_where(
    coverage_repo: Path, graph_validator: Draft202012Validator
) -> None:
    cov = analyse_fixture(coverage_repo, graph_validator).coverage
    assert cov is not None

    assert cov["files"] == {
        "discovered": 7,
        "resolved": 6,
        "byReason": {"unsupported-language": 1},
        "unresolved": [{"reason": "unsupported-language", "file": "tools/report.go"}],
    }

    deps = cov["dependencies"]
    # ./helper and @/util resolve; packages (express, importlib) and ./styles.css aren't counted.
    assert (deps["discovered"], deps["resolved"]) == (9, 2)
    assert deps["unresolved"] == [
        {"reason": "dynamic-import", "file": "api/server.js", "line": 13},
        {"reason": "not-found", "file": "src/app.ts", "line": 2, "subject": "./missing"},
        {"reason": "unresolved-alias", "file": "src/app.ts", "line": 4, "subject": "@/nope"},
        {
            "reason": "unsupported-language",
            "file": "src/app.ts",
            "line": 6,
            "subject": "./Widget.vue",
        },
        {"reason": "dynamic-import", "file": "src/app.ts", "line": 9},
        {"reason": "not-found", "file": "tools/loader.py", "line": 3, "subject": ".gone"},
        {"reason": "dynamic-import", "file": "tools/loader.py", "line": 7},
    ]

    assert cov["routes"] == {
        "discovered": 2,
        "resolved": 1,
        "byReason": {"dynamic-path": 1},
        "unresolved": [
            {
                "reason": "dynamic-path",
                "file": "api/server.js",
                "line": 6,
                "subject": "GET /items",
                "nodeId": "route:GET /items",
            }
        ],
        # Koa is in package.json with no adapter: a blind spot that can't be counted.
        "gaps": [{"reason": "unsupported-framework", "subject": "Koa"}],
    }


def test_oversized_files_are_reported_not_silently_dropped(
    coverage_repo: Path, graph_validator: Draft202012Validator
) -> None:
    (coverage_repo / "src" / "bundle.js").write_text("x" * (MAX_FILE_BYTES + 1), encoding="utf-8")
    cov = analyse_fixture(coverage_repo, graph_validator).coverage
    assert cov is not None
    assert {"reason": "too-large", "file": "src/bundle.js"} in cov["files"]["unresolved"]
    assert cov["files"]["discovered"] == 8


def test_counts_stay_exact_when_the_list_is_cut() -> None:
    cat = _Category()
    for i in range(MAX_ITEMS + 5):
        cat.miss("not-found", f"f{i:04}.ts", 1)
    cat.hit()
    out = cat.to_dict()
    assert (out["discovered"], out["resolved"]) == (MAX_ITEMS + 6, 1)
    assert len(out["unresolved"]) == MAX_ITEMS and out["truncated"] is True
    assert out["byReason"] == {"not-found": MAX_ITEMS + 5}


def test_integrity_rejects_counts_that_disagree_with_the_list() -> None:
    repo = RepoInfo("local", "x", SHA, "2026-12-09T00:00:00Z")
    bad = {"discovered": 3, "resolved": 1, "byReason": {}, "unresolved": []}
    graph = Graph(repo, coverage={"files": bad, "dependencies": bad, "routes": bad})
    assert any("counts don't match" in p for p in graph.check_integrity())


def test_ratio_never_rounds_up_to_100_percent() -> None:
    assert ratio({"discovered": 200, "resolved": 199}) == "199/200 (99%)"
    assert ratio({"discovered": 0, "resolved": 0}) == "0/0"


def test_cli_summary_says_analysis_coverage_and_the_top_reasons(
    coverage_repo: Path, graph_validator: Draft202012Validator
) -> None:
    cov = analyse_fixture(coverage_repo, graph_validator).coverage
    assert cov is not None
    text = lines(cov)
    assert "analysis coverage: files 6/7 (85%) · imports 2/9 (22%) · routes 1/2 (50%)" in text
    assert "accuracy" not in text
    assert "unresolved imports: 3 dynamic-import, 2 not-found, 1 unresolved-alias" in text
    assert "unsupported-framework: Koa" in text


def test_analyze_json_carries_coverage_counts(
    coverage_repo: Path, cli_validator: Draft202012Validator, capsys: pytest.CaptureFixture[str]
) -> None:
    from evident.cli import main

    assert main(["analyze", str(coverage_repo), "--no-llm", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert not list(cli_validator.iter_errors(out))
    assert out["stats"]["coverage"]["routes"] == {
        "discovered": 2,
        "resolved": 1,
        "byReason": {"dynamic-path": 1},
        "gaps": ["unsupported-framework: Koa"],
    }


def test_route_shaped_code_no_route_points_to_is_flagged(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    """Class H (undetected structure): a silent miss becomes an unresolved item. Look-alikes
    stay quiet: an axios call, Flask-Assets `register`, `@mock.patch('requests.get')`."""
    repo = tmp_path / "route-sites"
    shutil.copytree(FIXTURE.parent / "route-sites", repo)
    graph = analyse_fixture(repo, graph_validator)
    assert graph.coverage is not None
    assert [n.label for n in graph.nodes if n.type == "route"] == ["GET /known"]
    assert graph.coverage["routes"]["unresolved"] == [
        {
            "reason": "unrecognised-registration",
            "file": "app/aliased.py",
            "line": 6,
            "subject": "@r.post('/token')",
        },
        {
            "reason": "unrecognised-registration",
            "file": "app/views.py",
            "line": 10,
            "subject": "drf_router.register('users')",
        },
    ]
    assert (graph.coverage["routes"]["discovered"], graph.coverage["routes"]["resolved"]) == (3, 1)
