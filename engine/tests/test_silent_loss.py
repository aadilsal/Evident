"""Blind cohort 2 found three ways a change lost impact without saying so (F-035, F-036, F-037).
Each fix adds a warning only: the affected items stay the same. Made-up code, not the PRs."""

# ruff: noqa: E501 (before/after snippets read better on one line)
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .test_generic_gaps import _ids
from .test_shared_objects import _change, _rules


def _messages(out: dict[str, Any], rule: str) -> list[str]:
    return [
        r["message"] for r in out["results"] if r["type"] == "risk" and r["attrs"]["rule"] == rule
    ]


# --- F-035: a setting handed to package middleware ---------------------------------------------

CORS = {
    "package.json": '{"name": "api", "private": true, "dependencies": {"express": "4", "cors": "2"}}',
    "app.js": (
        "const express = require('express');\n"
        "const cors = require('cors');\n"
        "const app = express();\n"
        "const corsOptions = {\n"
        "  origin: function (origin, callback) {\n"
        "    callback(null, true);\n"
        "  },\n"
        "};\n"
        "app.use(cors(corsOptions));\n"
        "app.get('/users', (req, res) => res.json([]));\n"
        "app.post('/users', (req, res) => res.json({}));\n"
        "app.options('*', cors(corsOptions));\n"
        "module.exports = app;\n"
    ),
}


def test_a_setting_passed_to_package_middleware_says_every_route_behind_it_may_be_affected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, CORS, "app.js", "callback(null, true)", "callback(null, false)")
    (hit,) = [r for r in out["results"] if r["type"] == "risk" and "middleware" in r["message"]]
    assert hit["evidence"] == ["app.js:9"]  # the use() line; app.options('*', ...) is a route
    # A warning, not new impact: the routes behind it aren't claimed.
    assert "route:GET /users" not in _ids(out, "route")


# --- F-036: a method the framework calls, with only possible callers ---------------------------

SERIALIZER = {
    "pyproject.toml": '[project]\nname = "watch"\nversion = "1"\ndependencies = ["djangorestframework"]\n',
    "watch/__init__.py": "",
    "watch/serializers.py": (
        "from rest_framework import serializers\n"
        "\n"
        "\n"
        "class SiteSerializer(serializers.ModelSerializer):\n"
        "    def create(self, validated_data):\n"
        "        return validated_data\n"
    ),
    "watch/jobs.py": ("def seed(store):\n    return store.create(name='x')\n"),
}


def test_a_method_with_only_possible_callers_has_no_certain_dependent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(
        tmp_path,
        capsys,
        SERIALIZER,
        "watch/serializers.py",
        "return validated_data",
        "return dict(validated_data)",
    )
    # `store.create()` may be this method; the framework's own call isn't visible at all.
    assert "unknown-dependents" in _rules(out)
    assert any("SiteSerializer.create" in m for m in _messages(out, "unknown-dependents"))


# --- F-037: a method name shared by too many classes to list ------------------------------------

MODELS = "\n\n".join(
    f"class {c}:\n    def to_dict(self):\n        return {{'kind': '{c.lower()}'}}"
    for c in ("Fuel", "Trip", "Car", "Driver")
)
SHARED_NAME = {
    "pyproject.toml": '[project]\nname = "odo"\nversion = "1"\n',
    "odo/__init__.py": "",
    "odo/models.py": MODELS + "\n",
    "odo/views.py": (
        "from odo.models import Fuel\n"
        "\n"
        "\n"
        "def create():\n"
        "    log = Fuel()\n"
        "    return log.to_dict()\n"
        "\n"
        "\n"
        "def listing(rows):\n"
        "    return [row.to_dict() for row in rows]\n"
    ),
}


def test_calls_on_unknown_objects_that_may_reach_a_changed_method_are_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(
        tmp_path, capsys, SHARED_NAME, "odo/models.py", "'kind': 'fuel'", "'kind': 'fuel', 'v': 2"
    )
    hits = [m for m in _messages(out, "unknown-path") if "to_dict" in m]
    assert hits and "odo/views.py:10" in str(out)
    assert "listing" in hits[0]
    # Not claimed as affected: four classes have the name, nothing says which one runs.
    assert "sym:odo/views.py#listing" not in _ids(out, "affected")


# --- Angular: templates read the code, and Evident doesn't read templates ----------------------

ANGULAR = {
    "package.json": '{"name": "shop", "private": true, "dependencies": {"@angular/core": "20"}}',
    "client/session.service.ts": (
        "import { map } from 'rxjs';\n"
        "import { Injectable } from '@angular/core';\n"
        "\n"
        "@Injectable({ providedIn: 'root' })\n"
        "export class SessionService {\n"
        "  current() {\n"
        "    return null;\n"
        "  }\n"
        "}\n"
    ),
    "client/header.component.ts": (
        "import { Component, inject } from '@angular/core';\n"
        "import { SessionService } from './session.service';\n"
        "\n"
        "@Component({ selector: 'app-header', templateUrl: './header.component.html' })\n"
        "export class HeaderComponent {\n"
        "  session = inject(SessionService);\n"
        "}\n"
    ),
    "client/header.component.html": "@if (session.current() === null) { <a>Sign in</a> }\n",
    "client/price.ts": "export function price(n: number) {\n  return n;\n}\n",
    "client/total.component.ts": (
        "import { Component } from '@angular/core';\n"
        "import { price } from './price';\n"
        "\n"
        "@Component({ selector: 'app-total', template: '{{ total() }}' })\n"
        "export class TotalComponent {\n"
        "  total() {\n"
        "    return price(2);\n"
        "  }\n"
        "}\n"
    ),
    "server/tax.ts": (
        "export function tax(n: number) {\n  return n;\n}\n"
        "\n"
        "export function bill(n: number) {\n  return tax(n);\n}\n"
    ),
}


def _angular(out: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in out["results"] if r["type"] == "risk" and "Angular" in r["message"]]


def test_changed_code_in_an_angular_file_says_templates_are_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(
        tmp_path, capsys, ANGULAR, "client/session.service.ts", "return null", "return undefined"
    )
    (hit,) = _angular(out)
    assert hit["attrs"] == {"rule": "unknown-dependents", "level": "MEDIUM"}
    assert hit["evidence"] == ["client/session.service.ts:2"]  # the @angular/core import
    assert "header.component.html" not in str(out)  # a warning: the template isn't claimed


def test_a_change_that_reaches_an_angular_file_says_templates_are_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _change(tmp_path, capsys, ANGULAR, "client/price.ts", "return n", "return n * 2")
    (hit,) = _angular(out)
    assert hit["evidence"] == ["client/total.component.ts:1"]


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("server/tax.ts", "return n;", "return n * 2;"),  # same repo, never reaches Angular code
        ("client/session.service.ts", "    return null;", "      return null;"),  # formatting
    ],
)
def test_changes_that_no_angular_template_can_see_do_not_warn(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str
) -> None:
    assert not _angular(_change(tmp_path, capsys, ANGULAR, name, old, new))
