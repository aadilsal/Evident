"""Symbol inventory: every named function, method and class, with evidence and a status.

Step 2A of full-symbol extraction: discovery only, no relationships yet. A symbol that isn't in
the inventory isn't known to be absent. Anything that looks like a definition Evident can't
see is reported (ADR-0011, failure class H):

- resolved: a definition with a location (`def f`, `class C`, `C.method`, `const f = () => …`)
- suspected: a name called like a function but bound to a call result (`h = make_handler()`)
- dynamic registration: a name bound at runtime (`globals()[x] = f`, `exports[x] = f`); there
  is nothing to name, so it's a coverage item only
"""

from __future__ import annotations

import re
from typing import Any

from evident.coverage import _Category
from evident.link import Project, Sym
from evident.models import JSON, Node
from evident.universal.js import MODULE

ANON = re.compile(r"^L\d+(@L\d+)?$")  # callbacks: no name, so not a symbol
ROLES = ("handler", "middleware", "function")


def _is_anon(scope: str) -> bool:
    return any(ANON.match(part) for part in scope.split("."))


def _kind(scope: str, classes: dict[str, Any]) -> str:
    owner = scope.rsplit(".", 1)[0] if "." in scope else ""
    return "method" if owner in classes else "function"


def _node_id(file: str, scope: str, ids: set[str]) -> str | None:
    return next((i for r in ROLES if (i := f"{r}:{file}#{scope}") in ids), None)


def _called_names(project: Project) -> set[tuple[str, str]]:
    """(file, name) of module-level bindings that something calls like a function."""
    out: set[tuple[str, str]] = set()
    for file, s in project.js.items():
        for info in s.get("scopes", {}).values():
            for call in info.get("calls", []):
                chain = call["c"]
                if len(chain) != 1:
                    continue
                target = project.resolve(file, chain[0])
                if isinstance(target, Sym):
                    out.add((target.file, target.name))
    return out


def inventory(project: Project, nodes: list[Node]) -> tuple[list[JSON], JSON]:
    """Symbols (resolved and suspected) for the graph, and the `symbols` coverage category."""
    ids = {n.id for n in nodes}
    called = _called_names(project)
    cat = _Category()
    symbols: list[JSON] = []
    for file, s in sorted(project.js.items()):
        classes: dict[str, Any] = s.get("classes", {})
        scopes: dict[str, Any] = s.get("scopes", {})
        for name, info in sorted(classes.items()):
            symbols.append(
                {
                    "kind": "class",
                    "name": name,
                    "file": file,
                    "line": info["line"],
                    "endLine": max(info.get("end", info["line"]), info["line"]),
                    "status": "resolved",
                }
            )
            cat.hit()
        for scope, info in sorted(scopes.items()):
            if scope == MODULE or _is_anon(scope):
                continue
            entry: JSON = {
                "kind": _kind(scope, classes),
                "name": scope,
                "file": file,
                "line": info["line"],
                "endLine": max(info.get("end", info["line"]), info["line"]),
                "status": "resolved",
            }
            node_id = _node_id(file, scope, ids)
            if node_id is not None:
                entry["nodeId"] = node_id
            symbols.append(entry)
            cat.hit()
        for name, var in sorted(s.get("vars", {}).items()):
            if (file, name) not in called or var.get("fns") or name in scopes or name in classes:
                continue
            if not var.get("callee") and not var.get("new"):
                continue  # bound to something we can read (a literal, another name)
            if f"model:{name}" in ids:  # `User = mongoose.model('User')`: the ORM adapter read it
                symbols.append(
                    {
                        "kind": "binding",
                        "name": name,
                        "file": file,
                        "line": var["line"],
                        "endLine": max(var.get("end", var["line"]), var["line"]),
                        "status": "resolved",
                        "nodeId": f"model:{name}",
                    }
                )
                cat.hit()
                continue
            symbols.append(
                {
                    "kind": "binding",
                    "name": name,
                    "file": file,
                    "line": var["line"],
                    "endLine": max(var.get("end", var["line"]), var["line"]),
                    "status": "suspected",
                    "reason": "dynamic-definition",
                }
            )
            cat.miss("dynamic-definition", file, var["line"], subject=name)
        for at in s.get("dynDefs", []):
            cat.miss("dynamic-registration", file, at)
    return symbols, cat.to_dict()
