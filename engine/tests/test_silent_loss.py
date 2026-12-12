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
