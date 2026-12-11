"""Benchmark scoring follows docs/labelling-guide.md: match keys, optional items, the CI gate."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from evident.bench import (
    Item,
    Score,
    held_out_report,
    norm_path,
    predictions,
    regressions,
    route_key,
    score,
    strict,
    truth_items,
)
from tests.graph_helpers import analyse_fixture


def test_match_keys_ignore_param_names_and_keep_layouts_apart() -> None:
    assert norm_path("/u/:userId/") == "/u/:_"
    assert norm_path("/sign-in/:sign-in*?") == "/sign-in/:_"
    assert norm_path("action:actions/a.js#f") == "action:actions/a.js#f"
    assert route_key("get", "/d", "layout") != route_key("GET", "/d", "page")


def test_scores_express_fixture_against_labels(
    fixture_repo: Path, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(fixture_repo, graph_validator)
    gt = {
        "routes": [
            {"method": "GET", "path": "/health"},
            {"method": "GET", "path": "/api/users"},
            {"method": "GET", "path": "/api/users/:userId"},
            {"method": "POST", "path": "/api/users"},
            {"method": "GET", "path": "/api/invoices"},
            {"method": "POST", "path": "/api/invoices"},
            {"method": "DELETE", "path": "/api/legacy", "optional": True},
        ],
        "models": [{"name": "User"}, {"name": "Invoice"}, {"name": "AuditLog"}],
        "services": [{"provider": "stripe"}],
        "edges": [
            {"route": "POST /api/users", "model": "User", "op": "write"},
            {"route": "GET /api/users", "model": "User", "op": "read"},
            {"route": "GET /api/users/:id", "model": "User", "op": "read"},
            {"route": "GET /api/invoices", "model": "Invoice", "op": "read"},
            {"route": "POST /api/invoices", "model": "Invoice", "op": "write"},
            {"route": "GET /api/invoices", "model": "User", "op": "read", "optional": True},
        ],
    }
    req, opt = truth_items(gt)
    s = score(predictions(g), req, opt)
    assert {c: (v.tp, v.fp, v.fn) for c, v in s.items()} == {
        "routes": (6, 0, 0),
        "models": (3, 0, 0),
        "services": (1, 0, 0),
        "edges": (5, 0, 0),
    }


def test_dynamic_predictions_dont_cost_precision_but_count_as_unmatched() -> None:
    pred = {Item("routes", "PUT /*", dynamic=True), Item("routes", "GET /a")}
    req, opt = truth_items({"routes": [{"method": "GET", "path": "/a"}]})
    s = score(pred, req, opt)["routes"]
    assert (s.tp, s.fp, s.fn, s.precision) == (1, 0, 0, 1.0)
    assert s.hallucination == 0.5


def test_strict_score_gives_no_free_passes() -> None:
    pred = {Item("routes", "GET /a"), Item("routes", "GET /*", dynamic=True)}
    required, optional = {Item("routes", "GET /a")}, {Item("routes", "GET /b")}
    lenient = score(pred, required, optional)["routes"]
    assert (lenient.tp, lenient.fp, lenient.fn) == (1, 0, 0)
    hard = score(*strict(pred, required, optional), set())["routes"]
    assert (hard.tp, hard.fp, hard.fn) == (1, 1, 1)


def test_held_out_report_resamples_repos() -> None:
    def repo(tp: int, fp: int, fn: int) -> dict[str, Any]:
        s = {"routes": Score(tp=tp, fp=fp, fn=fn).to_dict()}
        return {"categories": s, "strict": s}

    r = held_out_report([repo(10, 0, 0), repo(0, 0, 10)], samples=500)["routes"]
    assert (r["repos"], r["items"], r["perfectRepos"], r["f1Worst"]) == (2, 20, 1, 0.0)
    recall = r["recall"]
    assert (recall["value"], recall["low"], recall["high"]) == (0.5, 0.0, 1.0)


def test_gate_fails_on_more_than_two_points() -> None:
    base = {"categories": {"routes": {"precision": 0.95, "recall": 0.90}}}
    ok = {"categories": {"routes": {"precision": 0.935, "recall": 0.90}}}
    bad = {"categories": {"routes": {"precision": 0.92, "recall": 0.90}}}
    assert regressions(ok, base) == []
    assert regressions(bad, base) == ["routes precision: 95.0% -> 92.0%"]


def test_history_appends_one_point_per_evident_commit(tmp_path: Path) -> None:
    from evident.bench import append_history

    summary = {
        "repos": [{}, {}],
        "categories": {
            "routes": {
                "precision": 1.0,
                "recall": 0.9,
                "f1": 0.947,
                "hallucinationRate": 0.0,
                "tp": 9,
            }
        },
    }
    path = tmp_path / "history.json"
    append_history(path, summary, "a" * 40)
    append_history(path, summary, "a" * 40)  # same commit: replaced, not duplicated
    append_history(path, summary, "b" * 40)
    runs = json.loads(path.read_text(encoding="utf-8"))["runs"]
    assert [r["evidentSha"] for r in runs] == ["a" * 40, "b" * 40]
    assert runs[0]["repos"] == 2 and "tp" not in runs[0]["categories"]["routes"]


def test_unlabelled_categories_are_left_out_of_a_repos_score() -> None:
    """A repo can label routes and models but not edges; its edge predictions must not count."""
    from evident.bench import Item, drop_unlabelled

    pred = {Item("routes", "GET /x"), Item("edges", "GET /x -> User read")}
    gt = {"unlabelled": ["edges"], "routes": [{"method": "GET", "path": "/x"}]}
    kept, skipped = drop_unlabelled(pred, gt)
    assert {i.category for i in kept} == {"routes"}
    assert skipped == {"edges"}
    assert drop_unlabelled(pred, {"routes": []}) == (pred, set())


def test_coverage_is_summed_over_repos_and_compared_with_the_baseline() -> None:
    from evident.bench import coverage_trend, total_coverage

    repos = [
        {"coverage": {"routes": {"discovered": 8, "resolved": 6}}},
        {"coverage": {"routes": {"discovered": 2, "resolved": 2}}},
        {},  # a run before coverage existed
    ]
    total = total_coverage(repos)
    assert total == {"routes": {"discovered": 10, "resolved": 8, "ratio": 0.8}}

    baseline = {"engineVersion": "0.6.0", "coverage": {"routes": {**total["routes"]}}}
    current = {
        "engineVersion": "0.7.0",
        "coverage": {
            "routes": {"discovered": 10, "resolved": 9, "ratio": 0.9},
            "symbols": {"discovered": 4, "resolved": 3, "ratio": 0.75},
        },
    }
    table = coverage_trend(current, baseline)
    assert "| routes | 80.0% (8/10) | 90.0% (9/10) | +10.0 pts |" in table
    assert "| symbols | n/a | 75.0% (3/4) | new |" in table


def test_honesty_counts_silent_misses() -> None:
    from evident.bench import honesty

    def repo(
        name: str, tp: int, fn: int, resolved: int, discovered: int, **cov: object
    ) -> dict[str, Any]:
        return {
            "repo": name,
            "categories": {
                "routes": {"tp": tp, "fn": fn, "recall": tp / (tp + fn) if tp + fn else 1}
            },
            "coverage": {"routes": {"resolved": resolved, "discovered": discovered, **cov}},
        }

    repos = [
        repo("flagged/by-unresolved", 1, 9, 0, 4),
        repo("flagged/by-gap", 0, 5, 0, 0, gaps=["unsupported-framework: Koa"]),
        repo("silent/looks-complete", 2, 8, 2, 2),
        repo("fine/full-recall", 10, 0, 10, 10),
        repo("fine/nothing-labelled", 0, 0, 2, 5),
    ]
    assert honesty(repos) == {
        "routes": {"missed": 3, "flagged": 2, "silent": ["silent/looks-complete"]}
    }


def test_pr_impact_scoring() -> None:
    from evident.bench import score_pr

    def row(
        kind: str, id_: str, conf: str | None = None, ev: list[str] | None = None
    ) -> dict[str, Any]:
        return {
            "type": kind, "id": id_, "evidence": ev or [],
            **({"attrs": {"confidence": conf}} if conf else {}),
        }  # fmt: skip

    diff = {
        "results": [
            row("changed", "sym:p.py#pay"),
            row("changed", "sym:p.py#log"),
            row("route", "route:POST /checkout", "medium", ["api.py:9", "c.py:7"]),
            row("affected", "sym:c.py#checkout", "high", ["c.py:7"]),
            row("affected", "sym:x.py#innocent", "high", ["x.py:3"]),
            row("route", "route:POST /refund", "low", ["api.py:14"]),
            row("unknown", "sym:p.py#pay"),
        ]
    }
    labels = {
        "affected": [
            {"id": "route:POST /checkout", "path": ["api.py:9", "c.py:7"]},
            {"id": "sym:c.py#checkout", "path": ["c.py:8"]},
            {"id": "route:POST /refund"},
            {"id": "route:GET /orders"},
        ]
    }
    assert score_pr(diff, labels) == {
        "recall": 0.75,  # 3 of 4 found, the low one included
        "precision": 0.6667,  # 2 of 3 high/medium claims confirmed; low isn't a claim
        "pathQuality": 0.5,  # checkout's path differs from the labeller's
        "unknownRate": 0.5,  # pay has an unknown, log doesn't
        "missed": ["route:GET /orders"],
        "falseClaims": ["sym:x.py#innocent"],
    }


def test_pr_scoring_v02_counts_edited_items_and_ignores_module_claims() -> None:
    """Scorer v0.2: a labelled route the change itself edits is found; `module:` isn't scored."""
    from evident.bench import score_pr

    diff = {
        "results": [
            {"type": "changed", "id": "route:POST /login", "evidence": ["r.ts:4"]},
            {"type": "affected", "id": "module:src/routes.ts", "attrs": {"confidence": "high"}},
            {"type": "route", "id": "route:GET /me", "attrs": {"confidence": "high"}},
        ]
    }
    labels = {"affected": [{"id": "route:POST /login"}, {"id": "route:GET /me"}]}
    score = score_pr(diff, labels)
    assert (score["recall"], score["precision"], score["falseClaims"]) == (1.0, 1.0, [])


def test_pr_summary_reports_sets_risk_distribution_and_low_precision(tmp_path: Path) -> None:
    from evident.prbench import summarize

    def labelled(pr: str, ids: list[str]) -> None:
        (tmp_path / pr).mkdir()
        body = "affected:\n" + "".join(f"  - id: '{i}'\n" for i in ids) if ids else "affected: []\n"
        (tmp_path / pr / "impacted.yaml").write_text(body, encoding="utf-8")

    def result(pr: str, risk: str, ids: list[str]) -> dict[str, Any]:
        rows = [{"type": "route", "id": i, "attrs": {"confidence": "high"}} for i in ids]
        return {"id": pr, "risk": risk, "diff": {"results": rows}}

    labelled("pr-001", ["route:GET /a"])  # regression set
    labelled("pr-051", ["route:GET /b"])  # validation: LOW but a route is affected -> silent
    labelled("pr-052", [])  # validation: LOW and nothing affected -> a correct LOW
    labelled("pr-053", ["route:GET /c"])
    out = summarize(
        [
            result("pr-001", "MEDIUM", ["route:GET /a"]),
            result("pr-051", "LOW", []),
            result("pr-052", "LOW", []),
            result("pr-053", "HIGH", ["route:GET /c"]),
        ],
        tmp_path,
    )
    assert out["regression-v1"]["riskDistribution"] == {"LOW": 0, "MEDIUM": 1, "HIGH": 0}
    v = out["blind-1"]
    assert v["riskDistribution"] == {"LOW": 2, "MEDIUM": 0, "HIGH": 1}
    assert (v["lowPrecision"], v["silentLow"], v["prsWithRouteImpact"]) == (0.5, 1, 2)
    assert (v["recall"], v["precision"]) == (0.5, 1.0)


def test_low_on_a_startup_change_is_silent(tmp_path: Path) -> None:
    from evident.prbench import summarize

    (tmp_path / "pr-051").mkdir()
    (tmp_path / "pr-051" / "impacted.yaml").write_text(
        '{"affected": [], "startup": "refuses a weak secret"}', encoding="utf-8"
    )
    row = {"id": "pr-051", "risk": "LOW", "diff": {"results": []}, "score": {}}
    out = summarize([row], tmp_path)["blind-1"]
    assert (out["silentLow"], out["lowPrecision"], out["prsWithStartupImpact"]) == (1, 0.0, 1)


def test_summary_weighs_repositories_and_separates_possible_claims(tmp_path: Path) -> None:
    from evident.prbench import summarize

    def row(i: int, repo: str, routes: dict[str, str]) -> dict[str, Any]:
        pid = f"pr-{i:03d}"
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "impacted.yaml").write_text(
            json.dumps({"affected": [{"id": "route:GET /a"}, {"id": "route:GET /b"}]}), "utf-8"
        )
        found = [
            {"type": "route", "id": r, "attrs": {"confidence": c, "kind": "route"}}
            for r, c in routes.items()
        ]
        noise = {"type": "affected", "id": "sym:a#B", "attrs": {"confidence": "high"}}
        noise["attrs"] = {"confidence": "high", "kind": "binding"}  # not scored
        return {"id": pid, "repo": repo, "risk": "MEDIUM", "diff": {"results": [*found, noise]}}

    both = {"route:GET /a": "high", "route:GET /b": "low"}
    rows = [row(51 + i, "big/one", both) for i in range(3)]
    rows.append(row(60, "small/two", {"route:GET /x": "low"}))
    s = summarize(rows, tmp_path)["blind-1"]
    assert (s["recall"], s["firmRecall"], s["precision"]) == (0.75, 0.375, 1.0)
    assert s["possiblePrecision"] == 0.75  # three right, one wrong
    assert s["macro"]["recall"] == 0.5  # 100% and 0%: the big repo doesn't outvote the small one
    assert s["interval95"]["recall"] is None  # two repositories are too few
    assert s["interval95"]["silentLowRate"][1] > 0.4  # 0 of 4 proves little
    assert s["reposWithoutSilentLow"] == 2


def test_more_prs_continue_the_round_robin_without_repeats() -> None:
    from evident.prbench import continue_round_robin

    def c(repo: str, n: int, rejected: str | None = None) -> dict[str, Any]:
        return {"repo": repo, "number": n, "rejected": rejected, "subject": ""}

    found = [c("a", 3), c("a", 2), c("a", 1, "too large"), c("b", 9), c("b", 8), c("b", 7)]
    have = [{"repo": "a", "number": 3}]
    picked = continue_round_robin(["a", "b"], found, have, 4)
    # b's turn is next; a runs out, then b goes on alone
    assert [(p["id"], p["repo"], p["number"]) for p in picked] == [
        ("pr-002", "b", 9), ("pr-003", "a", 2), ("pr-004", "b", 8), ("pr-005", "b", 7),
    ]  # fmt: skip


def test_corrected_labels_are_scored_apart_from_the_originals(tmp_path: Path) -> None:
    """An audit adds to a second file. The first score never moves (scorer v0.6)."""
    from evident.prbench import summarize

    folder = tmp_path / "pr-051"
    folder.mkdir()
    original = "affected:\n  - id: route:GET /a\n"
    (folder / "impacted.yaml").write_text(original, encoding="utf-8")
    row = {"type": "affected", "id": "sym:a.py#f", "attrs": {"confidence": "high"}}
    gone = {"type": "removed", "id": "route:GET /a", "attrs": {}}  # found, when labelled
    run = [{"id": "pr-051", "repo": "o/r", "risk": "MEDIUM", "diff": {"results": [row, gone]}}]
    before = summarize(run, tmp_path)["blind-1"]
    assert (before["recall"], before["precision"]) == (1.0, 0.5)

    (folder / "corrections.yaml").write_text("add:\n  - id: sym:a.py#f\n", encoding="utf-8")
    assert summarize(run, tmp_path)["blind-1"] == before
    assert summarize(run, tmp_path, corrected=True)["blind-1"]["precision"] == 1.0
    assert (folder / "impacted.yaml").read_text(encoding="utf-8") == original


def test_cohort_2_scores_agreed_labels_and_splits_applications_from_libraries(
    tmp_path: Path,
) -> None:
    from evident.prbench import summarize

    run = []
    for pr_id, group in (("pr-072", "application"), ("pr-073", "library")):
        (tmp_path / pr_id).mkdir()
        (tmp_path / pr_id / "impacted.yaml").write_text(
            "affected:\n  - id: sym:a.py#f\n", encoding="utf-8"
        )
        row = {"type": "affected", "id": "sym:a.py#f", "attrs": {"confidence": "high"}}
        run.append(
            {"id": pr_id, "repo": pr_id, "group": group, "risk": "MEDIUM",
             "diff": {"results": [row]}}
        )  # fmt: skip
    (tmp_path / "pr-073" / "agreed.yaml").write_text(
        "affected:\n  - id: sym:a.py#f\n  - id: sym:a.py#g\n", encoding="utf-8"
    )
    out = summarize(run, tmp_path)
    assert out["blind-2-application"]["recall"] == 1.0
    assert out["blind-2-library"]["recall"] == 0.5
    assert out["blind-2"]["prs"] == 2
