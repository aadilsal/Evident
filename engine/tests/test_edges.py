"""Regressions from held-out repos: reads and writes the engine lost because the model, service
or controller was reached indirectly. Exact edges, so an invented one fails too."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from jsonschema import Draft202012Validator

from evident.bench import predictions
from evident.models import Graph
from tests.graph_helpers import analyse_fixture, node_ids

Copy = Callable[[str], Path]


def route_edges(graph: Graph) -> set[str]:
    return {i.key for i in predictions(graph) if i.category == "edges"}


def test_models_through_a_module_and_classmethods(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("flask-model-access"), graph_validator)
    assert route_edges(g) == {
        "GET /inherited -> User read",
        "GET /query -> User read",
        "POST /inline -> Log write",
        "POST /loaded -> User read",
        "POST /loaded -> User write",
        # /ambiguous: Item is one of two models depending on a branch, so no edge is claimed.
    }


def test_services_held_by_a_module_by_self_or_injected(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("fastapi-services"), graph_validator)
    # The prefix is set in Settings.__init__.
    assert node_ids(g, "route") == {"route:GET /api/users", "route:PATCH /api/users"}
    assert route_edges(g) == {
        "GET /api/users -> User read",
        "PATCH /api/users -> User read",
        "PATCH /api/users -> User write",
    }


def test_nest_router_module_and_comments_after_decorators(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("nest-router-module"), graph_validator)
    assert node_ids(g, "route") == {
        "route:GET /admin/stats",
        "route:POST /admin/stats/reset",
        "route:GET /admin/people/:id",
    }


def test_mongoose_schema_methods(copy_fixture: Copy, graph_validator: Draft202012Validator) -> None:
    g = analyse_fixture(copy_fixture("mongoose-schema-methods"), graph_validator)
    assert route_edges(g) == {
        "GET /posts -> Post read",
        "POST /posts -> Post write",
        "DELETE /posts -> Post write",
    }
