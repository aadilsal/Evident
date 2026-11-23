"""Regressions from repos outside the benchmark: prefixes that aren't plain literals, and code
that isn't part of the app. Exact routes, so a lost prefix or a phantom route fails."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from jsonschema import Draft202012Validator

from evident.analyze import analyze, discover
from evident.models import Graph
from tests.graph_helpers import analyse_fixture, edges, node, node_ids

Copy = Callable[[str], Path]
Route = tuple[str, float, bool]  # (evidence, confidence, dynamic)


def routes(graph: Graph) -> dict[str, Route]:
    return {
        n.label: (n.evidence[0].ref, n.confidence, bool(n.attrs.get("dynamic")))
        for n in graph.nodes
        if n.type == "route"
    }


def test_fastapi_prefixes_from_settings_and_helpers(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("fastapi-settings"), graph_validator)
    assert routes(g) == {
        # A settings default is in the source, but the environment can override it.
        "GET /api/v1/items/:item_id": ("app/items.py:9-11", 0.9, False),
        "POST /api/v1/items": ("app/items.py:14-18", 0.9, False),
        # register_routes(app): its parameter is the app, and prefixes normalise {params}.
        "GET /items/:item_id/notes": ("app/notes.py:6-8", 1.0, False),
        "GET /ping": ("app/register.py:7-9", 1.0, False),
        # The prefix is computed at run time: kept, but never presented as a fact.
        "GET /hidden": ("app/hidden.py:6-8", 0.4, True),
    }


def test_sqlmodel_schemas_are_not_tables(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("fastapi-settings"), graph_validator)
    assert node_ids(g, "model") == {"model:Item"}
    assert [f.message for f in g.findings if f.rule == "unused-model"] == []


def test_django_variable_prefixes_and_pattern_lists(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("django-prefix"), graph_validator)
    # `prefix` is "" unless a branch changes it, so those routes are inferred.
    assert routes(g) == {
        "GET /login": ("site_conf/urls.py:11", 0.5, False),
        "GET /items/:pk/edit": ("shop/urls.py:6", 0.5, False),
        "GET /items/:pk/remove": ("shop/urls.py:7", 0.5, False),
        "GET /v2/items/:pk/edit": ("shop/urls.py:6", 0.5, False),
        "GET /v2/items/:pk/remove": ("shop/urls.py:7", 0.5, False),
        "GET /extra": ("shop/urls.py:10", 0.5, False),
        "GET /inline/one": ("site_conf/urls.py:13", 1.0, False),
        "GET /inline/two": ("site_conf/urls.py:13", 1.0, False),
        "GET /mod/api": ("shop/api_urls.py:5", 1.0, False),
        "GET /hidden": ("shop/hidden_urls.py:5", 0.4, True),
    }


def test_flask_prefix_through_init_app(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("flask-prefix"), graph_validator)
    assert routes(g) == {"GET /api/public/v1/users": ("app/api.py:11-13", 0.9, False)}


def test_express_mounts(copy_fixture: Copy, graph_validator: Draft202012Validator) -> None:
    g = analyse_fixture(copy_fixture("express-mounts"), graph_validator)
    assert routes(g) == {
        "GET /api/listed/users/users": ("src/users.js:4", 1.0, False),
        "GET /api/listed/teams/teams": ("src/teams.js:4", 1.0, False),
        "GET /api/listed/docs/docs": ("src/docs.js:4", 1.0, False),
        "GET /chained/a": ("src/chained.js:4", 1.0, False),
        "POST /chained/b": ("src/chained.js:5", 1.0, False),
        "GET /admin/admin": ("src/admin.js:4", 0.9, False),
        "GET /computed": ("src/computed.js:4", 0.4, True),
        "GET /late/open": ("src/late.js:4", 1.0, False),
        "GET /late/one": ("src/late.js:6", 1.0, False),
    }
    # Order still decides what a middleware guards, also inside `module.exports = (app) => ...`.
    guarded = {e.split("->")[1] for e in edges(g, "guards")}
    assert guarded == {"route:GET /admin/admin", "route:GET /late/one"}


def test_commonjs_barrels_keep_route_to_model_edges(
    copy_fixture: Copy, graph_validator: Draft202012Validator
) -> None:
    g = analyse_fixture(copy_fixture("express-barrel"), graph_validator)
    service = "src/services/user.service.js"
    assert edges(g, "reads", "writes") == {
        f"reads:function:{service}#all->model:User": [f"{service}:3"],
        f"writes:function:{service}#add->model:User": [f"{service}:4"],
    }
    controller = "src/controllers/user.controller.js"
    assert edges(g, "calls") == {
        f"calls:handler:{controller}#list->function:{service}#all": [f"{controller}:3"],
        f"calls:handler:{controller}#create->function:{service}#add": [f"{controller}:4"],
    }


def test_fastify_autoload(copy_fixture: Copy, graph_validator: Draft202012Validator) -> None:
    g = analyse_fixture(copy_fixture("fastify-autoload"), graph_validator)
    assert routes(g) == {
        "GET /": ("src/routes/home.ts:2", 1.0, False),
        "GET /api/tasks/:id": ("src/routes/api/tasks/index.ts:2", 1.0, False),
        "POST /api/tasks": ("src/routes/api/tasks/index.ts:3", 1.0, False),
        "GET /api/users/:userId/posts": ("src/routes/api/users/_userId/index.ts:2", 1.0, False),
        "GET /custom/x": ("src/routes/api/custom.ts:4", 1.0, False),
    }


def test_nest_constant_prefix(copy_fixture: Copy, graph_validator: Draft202012Validator) -> None:
    g = analyse_fixture(copy_fixture("nest-prefix"), graph_validator)
    assert routes(g) == {"GET /api/users/:id": ("src/users.controller.ts:6-9", 0.9, False)}
    assert node(g, "route:GET /api/users/:id")["source"] == "extracted"


def test_tests_are_out_of_scope_but_a_feature_called_tests_is_not(tmp_path: Path) -> None:
    for rel in (
        "package.json",
        "src/app.ts",
        "src/app.spec.ts",
        "src/__tests__/a.ts",
        "tests/unit/helper.ts",
        "api/tests/test_x.py",
        "api/tests/factories.py",
        "api/test_y.py",
        "src/app/tests/page.tsx",
        "src/app/.well-known/flags/route.ts",
        "exams/tests/urls.py",
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    assert {rel for rel, _, _ in discover(tmp_path)} == {
        "package.json",
        "src/app.ts",
        "src/app/tests/page.tsx",
        "src/app/.well-known/flags/route.ts",
        "exams/tests/urls.py",
    }


def test_a_framework_without_routes_is_reported(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("django\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    stack = analyze(str(tmp_path), use_llm=False).graph.stack
    assert stack is not None
    assert stack["message"].startswith("Django is in the manifests, but no routes")
