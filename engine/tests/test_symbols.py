"""Symbol inventory (step 2A): every symbol has a status; nothing is silently missing."""

from __future__ import annotations

import shutil
from pathlib import Path

from jsonschema import Draft202012Validator

from evident.models import Graph
from evident.share import payload

from .graph_helpers import analyse_fixture

FIXTURE = Path(__file__).parent / "fixtures" / "symbols"


def _graph(tmp_path: Path, validator: Draft202012Validator) -> Graph:
    repo = tmp_path / "symbols"
    shutil.copytree(FIXTURE, repo)
    return analyse_fixture(repo, validator)


def test_definitions_are_resolved_with_their_line_ranges(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    graph = _graph(tmp_path, graph_validator)
    resolved = {
        (s["file"], s["name"]): (s["kind"], s["line"], s["endLine"])
        for s in graph.symbols or []
        if s["status"] == "resolved"
    }
    assert resolved == {
        # module-level objects and constants, since graph schema 1.9.0
        ("pay/payment.py", "logger"): ("binding", 17, 17),
        ("pay/payment.py", "name"): ("binding", 19, 19),
        ("web/api.js", "key"): ("binding", 18, 18),
        ("pay/payment.py", "normal_function"): ("function", 1, 2),
        ("pay/payment.py", "PaymentService"): ("class", 5, 7),
        ("pay/payment.py", "PaymentService.refund"): ("method", 6, 7),
        ("pay/payment.py", "create_handler"): ("function", 10, 11),
        ("web/api.js", "normal"): ("function", 3, 5),
        ("web/api.js", "arrow"): ("function", 7, 7),
        ("web/api.js", "Svc"): ("class", 9, 13),
        ("web/api.js", "Svc.refund"): ("method", 10, 12),
    }


def test_callables_without_a_visible_definition_are_suspected_not_dropped(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    graph = _graph(tmp_path, graph_validator)
    suspected = [
        (s["file"], s["name"], s["line"], s["reason"])
        for s in graph.symbols or []
        if s["status"] == "suspected"
    ]
    # `handler = create_handler(); handler()` is called like a function: something callable
    # exists that Evident can't see into. `logger = create_handler()` is never called: no
    # evidence it's a function, so it isn't claimed either way.
    assert suspected == [
        ("pay/payment.py", "handler", 14, "dynamic-definition"),
        ("web/api.js", "make", 15, "dynamic-definition"),
    ]


def test_runtime_name_bindings_are_reported_as_unresolved(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    cov = _graph(tmp_path, graph_validator).coverage
    assert cov is not None
    assert cov["symbols"] == {
        "discovered": 12,
        "resolved": 8,
        "byReason": {"dynamic-definition": 2, "dynamic-registration": 2},
        "unresolved": [
            {
                "reason": "dynamic-definition",
                "file": "pay/payment.py",
                "line": 14,
                "subject": "handler",
            },
            {"reason": "dynamic-registration", "file": "pay/payment.py", "line": 20},
            {"reason": "dynamic-definition", "file": "web/api.js", "line": 15, "subject": "make"},
            {"reason": "dynamic-registration", "file": "web/api.js", "line": 19},
        ],
    }


def test_share_leaves_the_inventory_out(
    tmp_path: Path, graph_validator: Draft202012Validator
) -> None:
    graph = _graph(tmp_path, graph_validator)
    assert graph.symbols and "symbols" not in payload(graph)
    assert payload(graph)["coverage"]["symbols"]["discovered"] == 12
