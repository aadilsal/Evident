"""The PR comment from `evident diff --json`: draft 3 (docs/internal design), cut in the beta.

Finding, evidence, what couldn't be verified, review pointers that follow from a fact, and the
risk level last. Every line links to the code. Only what the reviewer is unlikely to know
already: functions in files the PR changes are left out. `worth` says whether there's anything
to say beyond the diff: if not, the App posts no comment, only the check run."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

JSON = dict[str, Any]
SHOWN = 3
# Files a reviewer reads anyway.
ROUTINE = re.compile(
    r"(^|/)(package(-lock)?\.json|[\w.-]*lock[\w.-]*|tsconfig[\w.]*\.json|\.[\w.-]+)$"
)
DEPLOY = re.compile(r"(?i)docker|compose|procfile|fly\.toml|\.service|npm run (start|dev)")
# Why the level isn't lower: the risk rules that raised it, in a reviewer's words.
RAISED = {
    "dangling-reference": "removed code is still used",
    "removed-route": "a route is no longer served",
    "public-entry-point": "it affects routes",
    "startup-impact": "it runs when the app starts",
    "command-impact": "it runs with a command",
    "launch-config": "how the app is started or built changed",
    "external-users": "applications that install the package may use it",
    "database-impact": "it involves the database",
    "sensitive-service": "it involves a sensitive service",
    "unknown-dependents": "what uses part of this code couldn't be verified",
    "unknown-path": "some of its impact is possible, not certain",
    "truncated-impact": "its impact goes further than Evident followed",
    "low-coverage": "part of it wasn't analysed",
}


@dataclass(frozen=True)
class Comment:
    title: str  # the finding, for the check run
    body: str  # markdown
    worth: bool  # something beyond the diff, an unknown or a pointer
    risk: str


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _more(items: list[Any], shown: int = SHOWN) -> str:
    return f", and {len(items) - shown} more" if len(items) > shown else ""


def _firm(x: JSON) -> bool:
    return bool((x.get("attrs") or {}).get("confidence") != "low")


def _label(x: JSON) -> str:
    return str(x["message"]).split("  [")[0]


def _name(x: JSON) -> str:
    return str(x["id"]).split("#")[-1]


def _file(x: JSON) -> str:
    return str(x.get("id", ""))[4:].split("#")[0]


def _short(file: str) -> str:
    return "/".join(file.split("/")[-2:])


def _area(route: str) -> str:
    """A route's area from its path alone: `/api/v1/orders/:id` is `/api/v1/orders`."""
    parts = route.split(" ")[-1].strip("/").split("/")
    keep = 0
    while keep < len(parts) - 1 and re.fullmatch(r"api|v\d+", parts[keep]):
        keep += 1
    if not parts[keep] or parts[keep].startswith((":", "{", "<", "[")):
        return ""
    return "/" + "/".join(parts[: keep + 1])


def render(diff: JSON, repo: str, head: str, schemaless: frozenset[str] = frozenset()) -> Comment:
    """`repo` is owner/name, `head` the commit links point at. `schemaless`: model ids whose
    store needs no migration (document stores)."""
    rows: list[JSON] = diff.get("results", [])
    q: JSON = diff.get("query", {})

    def link(ref: str) -> str:
        file, _, at = ref.rpartition(":")
        line = at.split("-")[0]
        url = f"https://github.com/{repo}/blob/{head}/{quote(file)}#L{line}"
        return f"[{file.split('/')[-1]}:{line}]({url})"

    def of(kind: str) -> list[JSON]:
        return [x for x in rows if x.get("type") == kind]

    def others(n: int, word: str) -> str:
        return f" and {_plural(n, 'other ' + word)}" if n else ""

    rules: dict[str, list[JSON]] = {}
    for x in of("risk"):
        rules.setdefault(x["attrs"]["rule"], []).append(x)
    routes = [x for x in of("route") if _firm(x)]
    maybe = [x for x in of("route") if not _firm(x)]
    # The one to name: shortest path first, then routes that change data.
    routes.sort(key=lambda x: (len(x["evidence"]), str(x["id"]).startswith("route:GET")))
    edited = [x for x in of("changed") if str(x.get("id", "")).startswith("route:")]
    gone = [x for x in of("removed") if x.get("id")]
    deleted = [x for x in of("removed") if not x.get("id")]
    edits = [x for x in of("changed") if str(x.get("id", "")).startswith("sym:")]
    # A reviewer has the changed files open: functions there are in the diff's neighbourhood.
    touched = {_file(x) for x in edits + of("removed") if str(x.get("id", "")).startswith("sym:")}
    touched |= {str(e).rpartition(":")[0] for x in of("changed") for e in x.get("evidence") or []}
    funcs = [
        x
        for x in of("affected")
        if _firm(x) and str(x["id"]).startswith("sym:") and _file(x) not in touched
    ]
    edits.sort(key=lambda x: str(x["message"]).endswith("(new)"))
    models = [str(x["id"]) for x in of("changed") if str(x.get("id", "")).startswith("model:")]
    unknown = of("unknown")
    users = [x for x in unknown if x["attrs"]["reason"] == "unknown-dependents"]
    calls = [x for x in unknown if x["attrs"]["reason"] != "unknown-dependents"]
    packages = [str(x["id"]).split(":", 1)[1] for x in of("external")]
    commands = sorted({str(x["id"]).split(":", 1)[1] for x in of("command")})
    starts = "startup-impact" in rules or any(DEPLOY.search(c) for c in commands)
    commands = [c for c in commands if not DEPLOY.search(c)]
    commands = [c for c in commands if not c.startswith("importing")] or commands
    migration = any(
        "migration(s) changed" in x["message"] for x in rules.get("database-impact", [])
    )
    unread: list[str] = []
    routine: list[str] = []
    for x in rules.get("low-coverage", []):
        if "Evident doesn't read: " in x["message"]:
            listed = x["message"].split("Evident doesn't read: ")[1].split("; ")[0]
            files = listed.split(" and ")[0].split(", ")
            unread = [f for f in files if not ROUTINE.search(f)]
            routine = [f for f in files if ROUTINE.search(f)]

    # Routes the PR edits (or whose handler it edits) are in the diff already. What a reviewer
    # can't see there is everything else the change reaches, so that comes first.
    edited_ids = {x["id"] for x in edited} | {x["id"] for x in routes if len(x["evidence"]) == 1}
    beyond = [x for x in routes if x["id"] not in edited_ids]
    edited_names = sorted(str(i)[6:] for i in edited_ids)
    callers = {tuple(x["evidence"]): _name(x) for x in of("affected") if x["id"].startswith("sym:")}
    groups: dict[str, list[JSON]] = {}
    for x in beyond:  # routes that get there through the same last step are one finding
        groups.setdefault(x["evidence"][-1], []).append(x)
    ranked = sorted(
        groups.items(),
        key=lambda g: (
            g[1][0]["attrs"]["confidence"] != "high",
            len(g[1][0]["evidence"]),
            -len(g[1]),
        ),
    )

    changed_one = len({_name(x) for x in edits}) == 1
    files = list(dict.fromkeys(_short(_file(x)) for x in funcs))

    def why(start: str, chain: list[str], verb: str, done: str) -> str:
        """Why the reviewer sees this, from the evidence: each step is a call in the code."""
        names = [callers.get(tuple(chain[i:])) for i in range(1, len(chain))]
        if verb == "runs" and names and names[0] is None:  # an inline handler has no name
            names, verb = names[1:], "has a handler that calls"
        if None in names:
            return ""
        steps = [f"`{n}`" for n in names if n]
        if len(steps) > 3:
            steps = [*steps[:2], f"{len(steps) - 2} more steps"]
        changed = f"the changed {target}" if changed_one else target
        said = f"`{start}` isn't {done} by this PR, but it {verb} "
        return said + "".join(f"{x}, which calls " for x in steps) + changed + "."

    # 1. The finding: where a mistake in this change would show up, if it's beyond the diff
    reason = ""
    focus: tuple[str, str] | None = None  # where to look first, outside the diff
    target = f"`{_name(edits[0])}`" if changed_one else "the changed code"
    updated = f"the updated {target}" if changed_one else target
    if gone:
        head_line = f"Removes `{str(gone[0]['id'])[6:]}`" + others(len(gone) - 1, "route")
    elif "dangling-reference" in rules:
        head_line = rules["dangling-reference"][0]["message"].split(": ", 1)[1]
    elif ranked:
        first = ranked[0][1][0]
        areas = {_area(str(x["id"])) for x in beyond}
        if len(beyond) > 1 and len(areas) == 1 and "" not in areas:
            where = f"{len(beyond)} routes under `{areas.pop()}`"
        else:
            where = f"`{_label(first)}`" + others(len(beyond) - 1, "route")
        head_line = f"If this change is wrong, it shows up in {where} this PR doesn't edit"
        reason = why(_label(first), first["evidence"], "runs", "edited")
        focus = (
            f"`{_label(first)}` still behaves as expected",
            f"it runs {target}, but isn't edited by this PR",
        )
    elif packages:
        head_line = f"Changes what `{packages[0]}` offers to other applications"
    elif edited_names:
        head_line = "Changes the code behind " + (
            f"`{edited_names[0]}`" if len(edited_names) == 1 else f"{len(edited_names)} routes"
        )
    elif funcs:
        if len(funcs) == 1:
            where = f"`{_name(funcs[0])}` in `{files[0]}`"
        elif len(files) == 1:
            where = f"{len(funcs)} functions in `{files[0]}`"
        else:
            where = f"{len(funcs)} functions in {len(files)} files"
        head_line = f"If this change is wrong, it shows up in {where}, which this PR doesn't change"
        reason = why(_name(funcs[0]), funcs[0]["evidence"], "calls", "changed")
        focus = (
            f"`{_name(funcs[0])}` still works with {updated}",
            f"it depends on {target}, but isn't changed by this PR",
        )
    elif commands and not starts:
        head_line = f"Changes what runs with `{commands[0].replace('importing or running ', '')}`"
    elif starts:
        head_line = "Changes code that runs when the app starts"
    elif unread and not edits:
        head_line = f"Changes `{unread[0]}`, which Evident can't read"
    elif users:
        head_line = f"Changes `{_name(users[0])}`, and Evident can't tell what uses it"
    elif q.get("risk") == "LOW":
        head_line = "Changes no code that runs today"
    else:
        head_line = "No effect found, but not everything was analysed"
    out = [f"### {head_line}", ""]
    if reason:
        out += [reason, ""]
    if edits:  # the most specific names: a method says more than its class
        names = [_name(x) for x in edits]
        names = list(
            dict.fromkeys(n for n in names if not any(m.startswith(n + ".") for m in names))
        )
        out += ["Changed: " + ", ".join(f"`{n}`" for n in names[:2]) + _more(names, 2), ""]

    # 2. Evidence
    if ranked:
        for step, group in ranked[:SHOWN]:
            shown = ", ".join(f"`{_label(x)}`" for x in group[:2]) + _more(group, 2)
            through = f" through `{callers[(step,)]}`" if (step,) in callers else ""
            path = " → ".join(link(e) for e in group[0]["evidence"][:4])
            out.append(f"- {shown}{through}: {path}")
        rest = sum(len(g) for _, g in ranked[SHOWN:])
        if rest:
            out.append(f"- {_plural(rest, 'more route')}, less directly")
        spread: dict[str, int] = {}
        for x in beyond:
            spread[_area(str(x["id"])) or "/"] = spread.get(_area(str(x["id"])) or "/", 0) + 1
        if len(spread) > 1:
            top = sorted(spread.items(), key=lambda a: -a[1])
            out.append(
                "- By area: " + ", ".join(f"`{a}` ({n})" for a, n in top[:SHOWN]) + _more(top)
            )
    elif funcs and not edited_names:
        out += [
            f"- `{_name(x)}`: {' → '.join(link(e) for e in x['evidence'][:4])}"
            for x in funcs[:SHOWN]
        ]
        per = {f: sum(_short(_file(x)) == f for x in funcs) for f in files}
        if len(per) > 1:
            top = sorted(per.items(), key=lambda a: -a[1])
            out.append(
                "- By file: " + ", ".join(f"`{a}` ({n})" for a, n in top[:SHOWN]) + _more(top)
            )
    if edited_names and (ranked or packages):
        out.append(
            f"- It also changes the code behind {_plural(len(edited_names), 'route')} directly"
        )
    elif len(edited_names) > 1 and not ranked:
        out.append("- " + ", ".join(f"`{n}`" for n in edited_names[:SHOWN]) + _more(edited_names))
    if edited_names and not ranked and not maybe:
        out.append("- No other route was found to depend on this")
    out.append("")

    # 3. Unknowns, two at most. Only open questions about code near the change earn a comment;
    # Evident's own blind spots and far-off callers stay in the check run when that's all there is.
    open_: list[str] = []
    near = 0
    if calls:
        verb = "is" if len(calls) == 1 else "are"
        at = link(calls[0]["evidence"][0])
        open_.append(
            f"{_plural(len(calls), 'call')} in the changed code {verb} decided at runtime ({at})"
        )
        near += 1
    own = [x for x in users if "no dependent found" in x["message"]]
    far = [x for x in users if x not in own]
    if own:
        named = ", ".join(f"`{_name(x)}` ({link(x['evidence'][0])})" for x in own[:2])
        open_.append(f"What uses {named}{_more(own, 2)}")
        near += 1
    if maybe:
        open_.append(
            f"{_plural(len(maybe), 'more route')} may be affected, such as `{_label(maybe[0])}`"
        )
        near += 1
    if unread:
        open_.append(
            ", ".join(f"`{f}`" for f in unread[:2])
            + _more(unread, 2)
            + " changed, and Evident can't read it"
            + ("" if len(unread) == 1 else " or them")
        )
    if not open_ and routine and not ranked and not edited_names:
        open_.append(f"`{routine[0]}` changed, and Evident doesn't analyse it")
    cov = rules.get("low-coverage", [])
    if (
        not open_
        and cov
        and not ranked
        and not edited_names
        and "hunks mapped" in cov[0]["message"]
    ):
        open_.append(f"Some edits are outside any function ({link(cov[0]['evidence'][0])})")
    if far:
        open_.append(
            f"What uses `{_name(far[0])}` ({link(far[0]['evidence'][0])}), further up the chain"
        )
    if open_:
        out += ["**Couldn't verify**", *[f"- {o}" for o in open_[:2]], ""]

    # 4. What to verify and the fact behind it, two at most
    todo = [
        (
            f"no client still calls `{str(x['id'])[6:]}`, or restore the route",
            "this PR removes it, and Evident can't see callers outside this repository",
        )
        for x in gone[:1]
    ]
    if "dangling-reference" in rules and not gone:
        what = rules["dangling-reference"][0]["message"].split(": ", 1)[-1]
        what = what.split(" was removed")[0].strip("`")
        todo.append(
            (
                f"the remaining uses of `{what}` are removed, or restore it",
                "this PR removes it, but code still uses it",
            )
        )
    needs_migration = [m for m in models if m not in schemaless]
    if needs_migration and not migration:
        todo.append(
            (
                f"whether `{needs_migration[0][6:]}` needs a migration",
                "the model changed, and no migration was found in this PR",
            )
        )
    if packages:
        todo.append(
            (
                f"applications that install `{packages[0]}` still work with this change",
                "they may depend on it, and Evident can't see them",
            )
        )
    if deleted and any(
        "deleted, with no" in y["message"] for y in rules.get("unknown-dependents", [])
    ):
        what = str(deleted[0]["message"]).split(" (")[0]
        todo.append(
            (f"nothing still needs `{what}`", "it was deleted, and Evident found no use of it left")
        )
    review = [*todo, *([focus] if focus else [])][:2]
    if review:
        out += ["**Review**", ""]
        for verify, because in review:
            out += [f"- **Verify:** {verify}", f"  - **Reason:** {because}"]
        out.append("")

    # 5. The level, last
    risk = str(q.get("risk", "MEDIUM"))
    fired = [r for r, xs in rules.items() if any(x["attrs"].get("level") == risk for x in xs)]
    raised = [text for r, text in RAISED.items() if r in fired]
    if risk == "LOW":
        because = ", because no existing running code changed"
    elif raised:
        because = f"{', not LOW' if risk == 'MEDIUM' else ','} because " + "; ".join(raised[:SHOWN])
        because += _more(raised)
    else:
        because = ""
    out += [f"<sub>Risk: {risk}{because}.</sub>", ""]
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    worth = bool(ranked or gone or "dangling-reference" in rules or packages or near or todo)
    worth = worth or bool(funcs and not edited_names) or starts or bool(commands)
    return Comment(head_line.replace("`", ""), body, worth, risk)


NOTHING = (
    "Evident found nothing this PR reaches beyond its own diff. The Evident check has the details."
)
