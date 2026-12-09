"""Symbol relations (step 2B): every edge has evidence and a status; unknown is never dropped."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from evident.models import Graph
from evident.share import payload

from .graph_helpers import analyse_fixture

FIXTURE = Path(__file__).parent / "fixtures" / "relations"
PAY = "sym:shop/payment.py#"


def _graph(tmp_path: Path, validator: Draft202012Validator) -> tuple[Path, Graph]:
    repo = tmp_path / "relations"
    shutil.copytree(FIXTURE, repo)
    return repo, analyse_fixture(repo, validator)


def _rels(graph: Graph) -> list[tuple[str, str, str | None, str, str | None, tuple[int, ...]]]:
    return [
        (
            r["type"],
            r["from"],
            r.get("to"),
            r["status"],
            r.get("reason"),
            tuple(e["startLine"] for e in r["evidence"]),
        )
        for r in graph.relations or []
    ]


def test_resolved_relations_name_both_ends_with_evidence(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    _, graph = _graph(tmp_path, graph_validator)
    resolved = {r for r in _rels(graph) if r[3] == "resolved"}
    assert {
        (
            "contains",
            PAY + "PaymentService",
            PAY + "PaymentService.process_payment",
            "resolved",
            None,
            (19,),
        ),
        (
            "calls",
            PAY + "PaymentService.process_payment",
            PAY + "validate_payment",
            "resolved",
            None,
            (20,),
        ),
        (
            "calls",
            PAY + "PaymentService.process_payment",
            PAY + "charge_card",
            "resolved",
            None,
            (21,),
        ),
        # a method called through a constructed instance: `PaymentService().process_payment()`
        (
            "calls",
            "sym:shop/checkout.py#checkout",
            PAY + "PaymentService.process_payment",
            "resolved",
            None,
            (6,),
        ),
        ("calls", "sym:shop/checkout.py#checkout", PAY + "PaymentService", "resolved", None, (5,)),
        ("imports", "module:shop/checkout.py", PAY + "PaymentService", "resolved", None, (1,)),
        ("imports", "module:shop/payment.py", "sym:shop/models.py#Payment", "resolved", None, (1,)),
    } <= resolved


def test_unknown_targets_are_kept_with_a_reason(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    _, graph = _graph(tmp_path, graph_validator)
    unresolved = [r for r in _rels(graph) if r[3] == "unresolved"]
    assert unresolved == [
        ("imports", "module:shop/checkout.py", None, "unresolved", "unknown-export", (1,)),
        ("calls", "sym:shop/checkout.py#checkout", None, "unresolved", "unknown-export", (7,)),
        (
            "calls",
            PAY + "PaymentService.process_payment",
            None,
            "unresolved",
            "dynamic-definition",
            (23,),
        ),
        (
            "calls",
            PAY + "PaymentService.process_payment",
            None,
            "unresolved",
            "dynamic-dispatch",
            (24,),
        ),
    ]
    assert graph.coverage is not None
    calls = graph.coverage["calls"]
    assert (calls["discovered"], calls["resolved"]) == (8, 5)
    assert calls["byReason"] == {
        "dynamic-definition": 1,
        "dynamic-dispatch": 1,
        "unknown-export": 1,
    }


def test_package_calls_are_out_of_scope_not_unknown(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    """`session.get(...)` is a call into SQLAlchemy: not a first-party relationship."""
    _, graph = _graph(tmp_path, graph_validator)
    assert not [r for r in graph.relations or [] if "session" in r.get("subject", "")]


def test_symbol_command_answers_what_a_change_touches(
    tmp_path: Path,
    graph_validator: Draft202012Validator,
    cli_validator: Draft202012Validator,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from evident.cli import main

    repo, _ = _graph(tmp_path, graph_validator)
    assert main(["symbol", "process_payment", "--repo", str(repo), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert not list(cli_validator.iter_errors(out))
    assert out["summary"] == (
        "method PaymentService.process_payment (shop/payment.py:19, resolved), in PaymentService: "
        "calls 2, called by 1; analysis coverage of its calls 2/4; "
        "unknown: 1 dynamic-definition, 1 dynamic-dispatch."
    )
    rows = {
        (r.get("via"), r.get("direction"), r.get("label") or r.get("message"))
        for r in out["results"]
    }
    assert {
        ("contains", "in", "PaymentService"),
        ("calls", "out", "validate_payment"),
        ("calls", "out", "charge_card"),
        ("calls", "in", "checkout"),
        ("calls", "out", "unresolved (dynamic-definition) refund_hook"),
        ("calls", "out", "unresolved (dynamic-dispatch)"),
        ("reads", "out", "Payment"),
    } <= rows


def test_share_leaves_relations_out(tmp_path: Path, graph_validator: Draft202012Validator) -> None:
    _, graph = _graph(tmp_path, graph_validator)
    assert graph.relations and "relations" not in payload(graph)


def test_aliases_inheritance_and_shadowed_stdlib_are_not_false_unknowns(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    repo = tmp_path / "relations-edges"
    shutil.copytree(FIXTURE.parent / "relations-edges", repo)
    graph = analyse_fixture(repo, graph_validator)
    calls = {
        (r.get("to"), r["status"], r.get("reason"), tuple(e["startLine"] for e in r["evidence"]))
        for r in graph.relations or []
        if r["type"] == "calls"
    }
    views = "sym:app/models.py#"
    assert calls == {
        # `models.NyaaTorrent()` and the single-target alias `models.User()` land on the class
        (views + "NyaaTorrent", "resolved", None, (11, 13)),
        # an inherited classmethod through the module: `models.Base.get(1)`
        (views + "Base.get", "resolved", None, (15,)),
        # `Torrent` is picked by a branch: honestly ambiguous
        (None, "unresolved", "indirect-binding", (12,)),
    }
    # Out of scope, so neither resolved nor unknown: `Upload.as_view` (inherited from Flask's
    # MethodView) and `logging.basicConfig` in a file that shadows the stdlib module's name.
    assert graph.coverage is not None
    assert graph.coverage["calls"]["byReason"] == {"indirect-binding": 1}
