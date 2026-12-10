"""Parse manifests and config as data. Never runs scripts; env files yield names only."""

from __future__ import annotations

import json
import re
from typing import Any

JSON = dict[str, Any]
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_PY_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments and trailing commas, leaving strings intact."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            out.append(ch)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        else:
            out.append(ch)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _load(text: str, jsonc: bool = False) -> Any:
    try:
        return json.loads(_strip_jsonc(text) if jsonc else text)
    except ValueError:
        return None


def _path_aliases(data: JSON) -> dict[str, list[str]]:
    """First-party names a package gives its own folders, as tsconfig-style `paths`: Node's
    `imports` (`"#db": "./src/db.js"`) and module-alias (`"_moduleAliases": {"@app": "./src"}`)."""
    out: dict[str, list[str]] = {}
    for name, target in (data.get("_moduleAliases") or {}).items():
        if isinstance(target, str):
            out[name] = [target]
            out[f"{name}/*"] = [f"{target.rstrip('/')}/*"]
    for name, target in (data.get("imports") or {}).items():
        if isinstance(target, dict):  # conditions: {"node": ..., "default": ...}
            target = next((t for t in reversed(target.values()) if isinstance(t, str)), None)
        if isinstance(target, str) and target.startswith("."):
            out[name] = [target]
    return out


def package_json(text: str) -> JSON:
    """Name, dependency names and workspace globs. Scripts are deliberately ignored."""
    data = _load(text)
    if not isinstance(data, dict):
        return {"error": "unparseable package.json"}
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        section = data.get(key)
        if isinstance(section, dict):
            deps.update(str(k) for k in section)
    ws = data.get("workspaces")
    if isinstance(ws, dict):
        ws = ws.get("packages")
    out: JSON = {"deps": sorted(deps)}
    if isinstance(data.get("name"), str):
        out["name"] = data["name"]
    if isinstance(ws, list):
        out["workspaces"] = [w for w in ws if isinstance(w, str)]
    for key in ("main", "module", "types"):
        if isinstance(data.get(key), str):
            out[key] = data[key]
    paths = _path_aliases(data)
    if paths:
        out["paths"] = paths
    return out


def tsconfig(text: str) -> JSON:
    data = _load(text, jsonc=True)
    if not isinstance(data, dict):
        return {"error": "unparseable tsconfig"}
    raw_opts = data.get("compilerOptions")
    opts: JSON = raw_opts if isinstance(raw_opts, dict) else {}
    out: JSON = {}
    if isinstance(opts.get("baseUrl"), str):
        out["baseUrl"] = opts["baseUrl"]
    paths = opts.get("paths")
    if isinstance(paths, dict):
        out["paths"] = {
            str(k): [t for t in v if isinstance(t, str)]
            for k, v in paths.items()
            if isinstance(v, list)
        }
    if isinstance(data.get("extends"), str):
        out["extends"] = data["extends"]
    return out


def env_names(text: str) -> list[str]:
    """Names declared in an example env file. Values are never kept."""
    return sorted({m.group(1) for ln in text.splitlines() if (m := _ENV_LINE.match(ln))})


def pnpm_workspace(text: str) -> list[str]:
    """`packages:` globs from pnpm-workspace.yaml (a tiny, safe subset of YAML)."""
    out, in_packages = [], False
    for raw in text.splitlines():
        ln = raw.split("#", 1)[0].rstrip()
        if not ln.strip():
            continue
        if not raw.startswith((" ", "\t", "-")):
            in_packages = ln.strip() == "packages:"
            continue
        item = ln.strip()
        if in_packages and item.startswith("-"):
            out.append(item[1:].strip().strip("'\""))
    return out


def python_deps(name: str, text: str) -> list[str]:
    """Distribution names from requirements*.txt or pyproject.toml, lower-cased."""
    names: set[str] = set()
    if name.endswith(".txt"):
        for ln in text.splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln and not ln.startswith("-") and (m := _PY_REQ.match(ln)):
                names.add(m.group(1).lower())
    else:
        for m in re.finditer(
            r"[\"']([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*[<>=~!;\"']", text
        ):
            names.add(m.group(1).lower())
        for m in re.finditer(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*=", text, re.M):
            names.add(m.group(1).lower())
    return sorted(names)


COMPOSE_NAMES = ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")


def compose_services(text: str) -> list[JSON]:
    """Services in a compose file: name, image, build, ports, depends_on, with line ranges.

    Uses the YAML node tree (no object construction, so no tags run) and never reads
    `environment:` values.
    """
    import yaml

    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return []
    if not isinstance(root, yaml.MappingNode):
        return []
    services = next(
        (v for k, v in root.value if isinstance(k, yaml.ScalarNode) and k.value == "services"),
        None,
    )
    if not isinstance(services, yaml.MappingNode):
        return []
    out: list[JSON] = []
    for key, body in services.value:
        if not isinstance(key, yaml.ScalarNode):
            continue
        svc: JSON = {
            "name": str(key.value),
            "line": key.start_mark.line + 1,
            "end": max(key.start_mark.line + 1, body.end_mark.line),
        }
        if isinstance(body, yaml.MappingNode):
            for k, v in body.value:
                field = k.value if isinstance(k, yaml.ScalarNode) else None
                if field == "image" and isinstance(v, yaml.ScalarNode):
                    svc["image"] = str(v.value)
                elif field == "build":
                    if isinstance(v, yaml.ScalarNode):
                        svc["build"] = str(v.value)
                    elif isinstance(v, yaml.MappingNode):
                        ctx = next((c for kk, c in v.value if kk.value == "context"), None)
                        if isinstance(ctx, yaml.ScalarNode):
                            svc["build"] = str(ctx.value)
                elif field == "ports" and isinstance(v, yaml.SequenceNode):
                    svc["ports"] = [str(p.value) for p in v.value if isinstance(p, yaml.ScalarNode)]
                elif field == "depends_on":
                    if isinstance(v, yaml.SequenceNode):
                        deps = [str(d.value) for d in v.value if isinstance(d, yaml.ScalarNode)]
                    elif isinstance(v, yaml.MappingNode):
                        deps = [str(d.value) for d, _ in v.value if isinstance(d, yaml.ScalarNode)]
                    else:
                        deps = []
                    svc["dependsOn"] = deps
        out.append(svc)
    return out


# Post-launch ecosystems: detected (so users get the fallback message), not mapped yet.
OTHER_MANIFESTS: dict[str, tuple[tuple[str, str], ...]] = {
    "pom.xml": (("spring-boot", "Spring Boot"),),
    "build.gradle": (("spring-boot", "Spring Boot"),),
    "build.gradle.kts": (("spring-boot", "Spring Boot"),),
    "go.mod": (("gin-gonic/gin", "Gin"), ("labstack/echo", "Echo"), ("go-chi/chi", "Chi")),
    "composer.json": (("laravel/framework", "Laravel"),),
    "Gemfile": (("rails", "Rails"),),
}
CSPROJ_MARKERS = (
    ("Microsoft.AspNetCore", "ASP.NET Core"),
    ("Microsoft.NET.Sdk.Web", "ASP.NET Core"),
)


def other_frameworks(name: str, text: str) -> list[str]:
    """Framework names a non-JS/Python manifest declares (substring match on the manifest text)."""
    markers = CSPROJ_MARKERS if name.endswith(".csproj") else OTHER_MANIFESTS.get(name, ())
    return sorted({label for needle, label in markers if needle in text})
