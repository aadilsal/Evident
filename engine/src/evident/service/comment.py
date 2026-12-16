"""The PR comment from `evident diff --json`, for a reviewer who didn't write the code (D-015).

What changed, where else it's used, one thing to check, and the risk level with its reasons.
Everything after that is folded. Only facts from the analysis and lines from the code: no model
writes any of it. `worth` is False when there's no use outside the PR and nothing to check: the
App then posts no comment, only the check run."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from evident.service.code import Code

JSON = dict[str, Any]
SHOWN = 3
LISTED = 100  # places in the folded list; GitHub cuts a comment at 65,536 characters
NO_CODE = Code()
RULES_URL = "https://github.com/aadilsal/Evident/blob/main/docs/risk-rules.md"
BUILD = re.compile(
    r"(^|/)(package(-lock)?\.json|[\w.-]*lock[\w.-]*|tsconfig[\w.]*\.json|\.[\w.-]+"
    r"|pyproject\.toml|setup\.(py|cfg)|requirements[\w.-]*\.txt|Makefile|[\w.-]+\.(toml|ini|cfg))$"
)
TEST = re.compile(
    r"(^|/)(__fixtures__|__tests__|__snapshots__|__mocks__|fixtures|tests?|specs?|testdata)/"
    r"|\.(test|spec)\.|\.snap$"
)
# Every risk rule that can raise the level, in a reviewer's words: what it found …
FOUND = {
    "dangling-reference": "code still uses something this PR removes",
    "removed-route": "this PR removes a route",
    "public-entry-point": "{routes} this code",
    "startup-impact": "this code runs when the app starts",
    "command-impact": "{commands} this code",
    "launch-config": "this PR changes how the app is built or started",
    "external-users": "applications that install this package may use it",
    "database-impact": "this code involves the database",
    "sensitive-service": "this code involves {sensitive}",
}
# … or what Evident couldn't do: these follow "Evident".
LIMITS = {
    "unknown-path": "couldn't confirm everything that uses this code",
    "unknown-dependents": "couldn't find what uses {ends}",
    "truncated-impact": "didn't follow every caller to the end",
    "low-coverage": "didn't read {unread}",
}
IMPORTS = re.compile(r"^\s*(import|from|export)\b|\brequire\(|^[\w$]+,?$")
DEPLOY = re.compile(r"(?i)docker|compose|procfile|fly\.toml|\.service")


@dataclass(frozen=True)
class Comment:
    title: str  # what changed, for the check run
    body: str  # markdown
    worth: bool  # used outside the PR, or something to check
    risk: str


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _split(said: str) -> str:
    """The engine's "a, b and 3 more" with the names as code."""
    more = re.search(r" and (\d+) more$", said)
    items = [_tick(n) for n in (said[: more.start()] if more else said).split(", ")]
    return _and([*items, f"{more[1]} more"] if more else items)


def _tick(text: object) -> str:
    """Text from the repository as code, so nothing in it becomes markup or a mention."""
    return "`" + " ".join(str(text).replace("`", "'").split()) + "`"


def _plain(text: str) -> str:
    """An engine message as text: no markup, links or mentions from names in it."""
    return re.sub(r"([\\`*_<>\[\]|~])", r"\\\1", text).replace("@", "@\u200b")


def _firm(x: JSON) -> bool:
    return bool((x.get("attrs") or {}).get("confidence") != "low")


def _short(file: str) -> str:
    return "/".join(file.split("/")[-2:])


def _name(x: JSON) -> str:
    kind, _, rest = str(x["id"]).partition(":")
    return _short(rest) if kind == "module" else rest.split("#")[-1]


def _said(x: JSON) -> str:
    return "default export" if _name(x) == "default" else _tick(_name(x))


def _file(x: JSON) -> str:
    kind, _, rest = str(x.get("id") or "").partition(":")
    if kind in ("sym", "module"):
        return rest.split("#")[0]
    return str((x.get("evidence") or [""])[0]).rpartition(":")[0]


def _uses(line: str, name: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(name.split('.')[-1])}(?!\w)", line))


def _places(rows: list[JSON], touched: frozenset[str] | set[str], edited: set[str]) -> list[JSON]:
    """Where the change is used outside the PR, closest first. One function, or one line, is
    one place, and a file that's only listed for its import isn't one when something in it is."""
    out = [
        x
        for x in rows
        if x.get("evidence")
        and (
            (x["type"] == "route" and x["id"] not in edited)
            or (x["type"] == "affected" and _file(x) not in touched)
        )
    ]
    inside = {_file(x) for x in out if not str(x["id"]).startswith("module:")}
    out = [x for x in out if not (str(x["id"]).startswith("module:") and _file(x) in inside)]
    out.sort(
        key=lambda x: (
            not _firm(x),
            len(x["evidence"]),
            x["type"] != "route",
            str(x["id"]).startswith(("route:GET", "module:")),
        )
    )
    seen: set[str] = set()
    kept = []
    for x in out:
        keys = {str(x["evidence"][0]), f"{_file(x)}#{_name(x)}"}
        if not keys & seen:
            kept.append(x)
        seen |= keys
    return kept


def _closest(places: list[JSON]) -> list[JSON]:
    """Three to show, from different files when there's a choice at the same distance."""
    left, out = list(places), list[JSON]()
    while left and len(out) < SHOWN:
        files = {_file(x) for x in out}
        level = (_firm(left[0]), len(left[0]["evidence"]))
        same = [x for x in left if (_firm(x), len(x["evidence"])) == level]
        pick = next((x for x in same if _file(x) not in files), same[0])
        left.remove(pick)
        out.append(pick)
    return out


def render(
    diff: JSON,
    repo: str,
    head: str,
    schemaless: frozenset[str] = frozenset(),
    code: Code = NO_CODE,
) -> Comment:
    """`repo` is owner/name, `head` the commit links point at. `schemaless`: model ids whose
    store needs no migration (document stores). `code`: the lines to quote."""
    rows: list[JSON] = diff.get("results", [])
    risk = str(diff.get("query", {}).get("risk", "MEDIUM"))

    def link(ref: str) -> str:
        file, _, at = ref.rpartition(":")
        line = at.split("-")[0]
        url = f"https://github.com/{repo}/blob/{head}/{quote(file)}#L{line}"
        return f"[{_plain(_short(file))}:{line}]({url})"

    def of(kind: str) -> list[JSON]:
        return [x for x in rows if x.get("type") == kind]

    rules: dict[str, list[JSON]] = {}
    for x in of("risk"):
        rules.setdefault(x["attrs"]["rule"], []).append(x)
    changed, removed = of("changed"), of("removed")
    edits = [x for x in changed if str(x["id"]).startswith("sym:")]
    models = [str(x["id"]) for x in changed if str(x["id"]).startswith("model:")]
    gone = [x for x in removed if x.get("id")]  # routes
    deleted = [str(x["message"]).split(" (")[0] for x in removed if not x.get("id")]
    touched = {_file(x) for x in changed + removed} | code.files
    # A route the PR edits, or whose handler it edits, is in the diff already.
    edited = {str(x["id"]) for x in changed if str(x["id"]).startswith("route:")}
    edited |= {str(x["id"]) for x in of("route") if _firm(x) and len(x["evidence"]) == 1}
    places = _places(of("route") + of("affected"), touched, edited)
    mixed = len({_firm(x) for x in places}) > 1
    names = {tuple(x["evidence"]): _name(x) for x in of("affected")}

    def target(x: JSON) -> JSON | None:
        """The changed code this place ends up using, named in the last line on the way."""
        if len(edits) == 1:
            return edits[0]
        line = code.lines.get(x["evidence"][-1], "")
        if IMPORTS.search(line):  # it may only name the file's other exports
            return None
        hit = {_name(e): e for e in edits if _uses(line, _name(e))}
        return next(iter(hit.values())) if len(hit) == 1 else None

    def place(x: JSON) -> str:
        via = names.get(tuple(x["evidence"][1:])) if len(x["evidence"]) > 1 else None
        line = code.lines.get(x["evidence"][0])
        through = f", through {_tick(via)}" if via else ""
        unsure = " (maybe)" if mixed and not _firm(x) else ""
        return f"- {_tick(_name(x))}{unsure}, {link(x['evidence'][0])}{through}" + (
            f": {_tick(line)}" if line else ""
        )

    # 1. What changed
    uses: dict[str, int] = {}
    for x in places:
        if (hit := target(x)) is not None:
            uses[hit["id"]] = uses.get(hit["id"], 0) + 1
    title = _headline(edits, gone, deleted, models, edited, rules, code, uses, risk)
    out = [f"### {title}", ""]

    # 2. Where else it's used
    if places:
        firm = [x for x in places if _firm(x)]
        n = len(firm or places)
        said = "Used" if firm else "May be used"
        maybe = f", and maybe in {len(places) - n} more" if len(places) > n else ""
        which = ". The closest three:" if len(places) > SHOWN else ":"
        out.append(f"{said} outside this PR in {_plural(n, 'place')}{maybe}{which}")
        out += ["", *map(place, _closest(places)), ""]
    wide = of("hub")
    if wide:  # the engine counts these callers and doesn't list them
        at = [e for x in rules.get("truncated-impact", []) for e in x.get("evidence") or []]
        for x in wide[:SHOWN]:
            count = re.search(r": (\d+) callers", str(x["message"]))
            where = next((f" ({link(e)})" for e in at if e.startswith(f"{_file(x)}:")), "")
            out.append(
                f"{'It also' if places else 'This change'} reaches {_tick(_name(x))}{where}, which "
                f"has {count[1] if count else 'many'} callers. That's too many for Evident to list."
            )
        out.append("")

    # 3. One thing to check
    check = _check(gone, deleted, models, schemaless, rules, link)
    if not check:
        pairs = [(x, target(x)) for x in _closest(places)]
        first, hit = next((p for p in pairs if p[1] is not None), (None, None))
        if first is not None and hit is not None:
            old, new = code.values.get(hit["id"], (None, None))
            what = (
                f"is still right when {_said(hit)} is {_tick(new)} instead of {_tick(old)}"
                if old and new and old != new
                else f"still works with the changed {_said(hit)}"
            )
            check = f"{_tick(_name(first))} {what} ({link(first['evidence'][0])})"
    if check:
        out += [f"**Check:** {check}.", ""]

    # 4. The level, with every reason
    routes = {str(x["id"]) for x in of("route") if _firm(x)} | edited
    out += [
        f"**Risk: {risk}.** {_reasons(risk, rules, len(routes), of('command'), of('unknown'))}",
        "",
    ]

    # 5. Folded: the rest
    if len(places) > SHOWN:
        listed = [place(x) for x in places[:LISTED]]
        if len(places) > LISTED:
            listed.append(f"- {len(places) - LISTED} more aren't listed here")
        out += _fold(f"All {len(places)} places", listed)
    limits = _limits(of("unknown"), of("external"), rules, link)
    if unsure := sum(not _firm(x) for x in places):
        them = "it" if unsure == 1 else "them"
        limits.insert(
            0,
            f"{_plural(unsure, 'place')} may not use the change: the code leads to {them}, "
            "but Evident can't tell whether the changed part is what runs there.",
        )
    if limits:
        out += _fold("What Evident couldn't check", [f"- {x}" for x in limits])
    if rules:
        lines = []
        for x in of("risk"):
            message = str(x["message"]).removeprefix(f"[{x['attrs'].get('level')}] ")
            message = message.removeprefix(f"{x['attrs']['rule']}: ")
            proof = ", ".join(link(e) for e in (x.get("evidence") or [])[:SHOWN])
            lines.append(
                f"- `{x['attrs']['rule']}` ({x['attrs'].get('level', risk)}): {_plain(message)}"
                + (f" ({proof})" if proof else "")
            )
        lines += ["", f"[What each rule means]({RULES_URL})"]
        out += _fold("The rules behind the risk level", lines)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    return Comment(title.replace("`", "")[:250], body, bool(places or wide or check), risk)


def _fold(title: str, lines: list[str]) -> list[str]:
    return ["<details>", f"<summary>{title}</summary>", "", *lines, "", "</details>", ""]


def _headline(
    edits: list[JSON],
    gone: list[JSON],
    deleted: list[str],
    models: list[str],
    edited: set[str],
    rules: dict[str, list[JSON]],
    code: Code,
    uses: dict[str, int],
    risk: str,
) -> str:
    """What the PR does to the code, from names, values and files."""

    def listed(items: list[str], word: str = "") -> str:
        if len(items) <= SHOWN:
            return _and(items)
        rest = len(items) - SHOWN + 1
        return _and([*items[: SHOWN - 1], f"{rest} other {word}s" if word else f"{rest} others"])

    if gone:
        return f"Removes {listed([_tick(str(x['id'])[6:]) for x in gone], 'route')}"
    if "dangling-reference" in rules:
        return f"Removes {_tick(_dangling(rules))}, which other code still uses"

    def new(x: JSON) -> bool:
        return str(x["message"]).endswith("(new)") and x["id"] not in code.existed

    ids = [str(x["id"]) for x in edits]  # a method says more than its class
    edits = [x for x in edits if not any(i.startswith(f"{x['id']}.") for i in ids)]
    edits.sort(key=lambda x: (-uses.get(x["id"], 0), x["id"] not in code.values))

    def label(x: JSON) -> str:
        old, now = code.values.get(x["id"], (None, None))
        value = f" ({_tick(old)} → {_tick(now)})" if old and now and old != now else ""
        return ("the " if _name(x) == "default" else "") + _said(x) + value

    was = [x for x in edits if not new(x)]
    added = [x for x in edits if new(x)]
    if edits:
        shown = was or added
        files = list(dict.fromkeys(_tick(_short(_file(x))) for x in shown))
        where = _and(files) if len(files) < SHOWN else f"{len(files)} files"
        text = f"{'Changes' if was else 'Adds'} {listed([label(x) for x in shown])}"
        if len(edited) == 1 and was:
            return f"{text}, the code behind {_tick(next(iter(edited))[6:])}"
        text += f" in {where}"
        more = (
            _and([_tick(_name(x)) for x in added])
            if 0 < len(added) < SHOWN
            else f"{len(added)} more"
        )
        if not was and edited:
            return f"{text}, and changes {_plural(len(edited), 'route')}"
        return text + (f", and adds {more}" if was and added else "")
    if models:
        return f"Changes the {listed([_tick(m[6:]) for m in models], 'model')} model" + (
            "s" if len(models) > 1 else ""
        )
    if edited:
        return f"Changes {listed([_tick(r[6:]) for r in sorted(edited)], 'route')}"
    if deleted:
        return f"Deletes {listed([_tick(d) for d in deleted])}"
    if risk == "LOW":
        return "Changes no code that runs today"
    unread, _ = _unread(rules)
    unread = [f for f in unread if not TEST.search(f)]
    if unread:
        return f"Changes {listed([_tick(_short(f)) for f in unread], 'file')}"
    if code.files:
        return f"Changes {listed([_tick(_short(f)) for f in sorted(code.files)], 'file')}"
    return "Changes nothing Evident can read"


def _dangling(rules: dict[str, list[JSON]]) -> str:
    said = str(rules["dangling-reference"][0]["message"])
    return said.split("dangling-reference: ")[-1].split(" was removed")[0].strip("`")


def _check(
    gone: list[JSON],
    deleted: list[str],
    models: list[str],
    schemaless: frozenset[str],
    rules: dict[str, list[JSON]],
    link: Any,
) -> str:
    """What follows by logic from a removal or a changed model."""
    if gone:
        return f"nothing still calls {_tick(str(gone[0]['id'])[6:])}, which this PR removes"
    if "dangling-reference" in rules:
        at = rules["dangling-reference"][0].get("evidence") or []
        where = f" at {link(at[0])}" if at else ""
        return f"the code that still uses {_tick(_dangling(rules))}{where}, or put it back"
    migrated = any("migration(s) changed" in x["message"] for x in rules.get("database-impact", []))
    needs = [m for m in models if m not in schemaless]
    if needs and not migrated:
        return (
            f"whether {_tick(needs[0][6:])} needs a migration. "
            "The model changed, and this PR has no migration"
        )
    if deleted and any(
        "deleted, with no" in x["message"] for x in rules.get("unknown-dependents", [])
    ):
        return (
            f"nothing still needs {_tick(deleted[0])}, which this PR deletes. "
            "Evident found no use of it"
        )
    return ""


def _reasons(
    risk: str,
    rules: dict[str, list[JSON]],
    routes: int,
    commands: list[JSON],
    unknown: list[JSON],
) -> str:
    """Every reason the rules gave, in one sentence."""
    if risk == "LOW":
        return "No existing code that runs changed."
    scripts = "importing or running "
    ran = dict.fromkeys(str(x["id"]).split(":", 1)[1] for x in commands)
    run = sorted(ran, key=lambda c: (c.startswith(scripts), bool(DEPLOY.search(c))))
    may = bool(commands) and not any(_firm(x) for x in commands)
    command = _tick(run[0].removeprefix(scripts)) if run else "a command or script"
    if len(run) > 1:
        command = f"{len(run)} commands or scripts, such as {command},"
    kinds = {"auth": "login", "payments": "payments"}
    paths = " ".join(str(x["message"]) for x in rules.get("sensitive-service", []))
    sensitive = [word for kind, word in kinds.items() if f"{kind} code path" in paths]
    ends = [_tick(_name(x)) for x in unknown if x["attrs"]["reason"] == "unknown-dependents"]
    files, more = _unread(rules)
    unread = len([f for f in files if not TEST.search(f)]) + more
    fill = {
        "routes": f"{routes} routes run" if routes != 1 else "1 route runs",
        "commands": f"{command} {'may run' if may else 'runs' if len(run) < 2 else 'run'}",
        "ends": "part of this code"
        if not ends
        else ends[0] + (f" and {_plural(len(ends) - 1, 'other name')}" if len(ends) > 1 else ""),
        "sensitive": _and(sensitive or ["a sensitive service"]),
        "unread": _plural(unread, "changed file") if unread else "every change in this PR",
    }
    fired = {r for r, xs in rules.items() if any(x["attrs"].get("level") != "INFO" for x in xs)}
    facts = [text.format(**fill) for r, text in FOUND.items() if r in fired]
    limits = [text.format(**fill) for r, text in LIMITS.items() if r in fired]
    if limits:
        facts.append(f"Evident {_and(limits)}")
    if not facts:
        return "The check run has the details."
    said = facts[0] if len(facts) == 1 else ", ".join(facts[:-1]) + ", and " + facts[-1]
    first, *rest = said.split("this code")  # named once, then "it"
    said = first + ("this code" + "it".join(rest) if rest else "")
    return said[0].upper() + said[1:] + "."


def _unread(rules: dict[str, list[JSON]]) -> tuple[list[str], int]:
    """Changed files Evident doesn't read, and how many more the engine only counted."""
    files: list[str] = []
    more = 0
    for x in rules.get("low-coverage", []):
        if "Evident doesn't read: " in x["message"]:
            said = x["message"].split("Evident doesn't read: ")[1].split("; ")[0]
            if found := re.search(r" and (\d+) more$", said):
                more += int(found[1])
                said = said[: found.start()]
            files += said.split(", ")
    return files, more


def _limits(
    unknown: list[JSON], external: list[JSON], rules: dict[str, list[JSON]], link: Any
) -> list[str]:
    """What the analysis couldn't settle, one plain sentence each."""
    out: list[str] = []
    calls = [x for x in unknown if x["attrs"]["reason"] != "unknown-dependents"]
    for x in calls[:10]:
        what = str(x["message"]).split("  [")[0].split(" ")[2:]
        out.append(
            f"{_tick(_name(x))} uses something Evident can't follow"
            + (f", {_tick(' '.join(what))}" if what else "")
            + f" ({link(x['evidence'][0])})."
        )
    if len(calls) > 10:
        out.append(f"{len(calls) - 10} more like these in the changed code.")
    ends = [x for x in unknown if x["attrs"]["reason"] == "unknown-dependents"]
    for x in ends[:10]:
        out.append(
            f"Nothing Evident can read uses {_tick(_name(x))} ({link(x['evidence'][0])}). "
            "Something else may."
        )
    if len(ends) > 10:
        out.append(f"The same goes for {len(ends) - 10} more.")
    for x in rules.get("unknown-path", []):
        for n, short, method in re.findall(
            r"(\d+) call\(s\) to \.(\S+)\(\) in .+? may run ([^\s;]+?)(?=[;.] |[;.]?$)",
            x["message"],
        ):
            out.append(
                f"{_plural(int(n), 'call')} to {_tick(f'.{short}()')} may run {_tick(method)}. "
                "Other classes have a method with that name, so Evident didn't follow them."
            )
        if "handed to middleware" in x["message"]:
            at = f" ({link(x['evidence'][0])})" if x.get("evidence") else ""
            out.append(f"This code is passed to `use()`{at}, so any route behind it may notice.")
    for x in rules.get("truncated-impact", []):
        if "past " in x["message"]:
            stops = x["message"].split("past ")[-1]
            out.append(f"Evident stopped following callers at {_split(stops)}.")
        elif ": " in x["message"]:
            hubs = x["message"].split(": ")[-1]
            out.append(f"Too many callers to follow all of them: {_split(hubs)}.")
    if any("Angular templates" in x["message"] for x in rules.get("unknown-dependents", [])):
        out.append("Evident doesn't read Angular templates, and some may use this code.")
    for x in external:
        package = _tick(str(x["id"]).split(":", 1)[1])
        out.append(f"Evident can't see the applications that install {package}.")
    for x in rules.get("low-coverage", []):
        if "hunks mapped" in x["message"]:
            at = f", such as {link(x['evidence'][0])}" if x.get("evidence") else ""
            out.append(f"Some edits are outside any function{at}.")
        if found := re.search(r"(\d+) changed file\(s\) in languages", x["message"]):
            out.append(f"{_plural(int(found[1]), 'file')} in a language Evident doesn't read.")
    files, more = _unread(rules)
    for f in files:
        if BUILD.search(f):
            out.append(f"{_tick(f)}: not read (build file).")
        elif not TEST.search(f):
            out.append(f"{_tick(f)}: not read.")
    if more:
        out.append(f"{_plural(more, 'more changed file')} not read.")
    return out


NOTHING = "Evident found no use of this change outside the PR. The Evident check has the details."
