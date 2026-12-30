"""The PR comment from `evident diff --json`, for a reviewer who didn't write the code (D-015).

A table of what changed, the specific thing to check with the lines behind it, and the risk level
with its reasons. Everything after that is folded. Only facts from the analysis and lines from
the code: no model writes any of it. `worth` is False when there's no use outside the PR and
nothing specific to check: the App then posts no comment, only the check run."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from evident.service import uses as use
from evident.service.code import Code, clip
from evident.service.notes import Inline

JSON = dict[str, Any]
SHOWN = 3
ROWS = 8  # changed items in the table before the rest are folded
NODES = 8  # in the path diagram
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
# … or what Evident couldn't do.
LIMITS = {
    "unknown-path": "some uses couldn't be confirmed",
    "unknown-dependents": "some code Evident couldn't trace further",
    "truncated-impact": "callers weren't followed to the end",
    "low-coverage": "{unread}",
}
# The same, where the phrase above can't follow "because".
MAIN = {"unknown-dependents": "Evident couldn't trace some of this code further"}
KINDS = (
    ("build", BUILD),
    ("style", re.compile(r"\.(css|scss|sass|less|styl)$")),
    (
        "template",
        re.compile(
            r"\.(html?|vue|svelte|ejs|hbs|pug|jade|haml|jinja2?|j2|mako|twig|erb|liquid|template)$"
        ),
    ),
    ("script", re.compile(r"\.(sh|bash|ps1|bat|cmd)$")),
    ("config", re.compile(r"\.(ya?ml|json5?|jsonc|conf|properties|xml)$")),
)
FOOTER = "<sub>Was this useful? React 👍 or 👎.</sub>"
STANCE = (
    "<sub>Evident doesn't approve or reject pull requests. It shows what this change reaches, "
    "with the lines that prove it, and what it couldn't follow.</sub>"
)
# Why a use is only possible, from the engine's reason, as a sentence a reviewer can check.
MAYBE = {
    "shared-object": "it's reached through a shared object ({0}), and Evident can't tell "
    "whether the changed part is what runs there",
    "guard": "it's behind a guard ({0}), and Evident can't tell whether the changed part of it "
    "runs for this route",
    "model-fields": "it uses the model but doesn't name the changed fields ({0})",
    "unknown-receiver": "the call may go to this method ({0}): its object's type is unknown",
    "overridden": "the call may go to this method or to an override of it ({0})",
}
KIND = {"binding": "value", "function": "function", "class": "class", "method": "method"}
LEVELS = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
IMPORTS = re.compile(r"^\s*(import|from|export)\b|\brequire\(|^[\w$]+,?$")
DEPLOY = re.compile(r"(?i)docker|compose|procfile|fly\.toml|\.service")


@dataclass(frozen=True)
class Comment:
    title: str  # what changed, for the check run
    body: str  # markdown
    worth: bool  # used outside the PR, or something specific to check
    risk: str
    inline: tuple[Inline, ...] = ()  # notes on changed lines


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


def _new(x: JSON, code: Code) -> bool:
    return str(x["message"]).endswith("(new)") and x["id"] not in code.existed


def _constant(x: JSON) -> bool:
    return str(x.get("message", "")).startswith("binding ")


@dataclass(frozen=True)
class Place:
    """One use of the change outside the PR."""

    row: JSON
    target: JSON | None  # the changed code it ends up using
    how: frozenset[str]  # how it decides something by the change, if it does
    tier: int  # 0 decides, 1 uses, 2 only prints, formats or returns

    @property
    def at(self) -> str:
        return str(self.row["evidence"][0])

    @property
    def level(self) -> tuple[bool, int, int, int]:
        return (not _firm(self.row), self.tier, -len(self.how), len(self.row["evidence"]))


def _rank(x: JSON, target: JSON | None, code: Code) -> Place:
    line = code.lines.get(str(x["evidence"][0]), "")
    if target is None or len(x["evidence"]) > 1 or IMPORTS.search(line):
        return Place(x, target, frozenset(), 1)
    how = use.decides(line, _name(target), _constant(target))
    shown = _constant(target) and use.shows(line, _name(target))
    return Place(x, target, frozenset(how), 0 if how else 2 if shown else 1)


def _places(
    found: list[Place], touched: frozenset[str] | set[str], edited: set[str]
) -> list[Place]:
    """Where the change is used outside the PR, uses that decide something by it first, then the
    closest. One function, or one line, is one place, and a file that's only listed for its
    import isn't one when something in it is."""
    out = [
        p
        for p in found
        if (p.row["type"] == "route" and p.row["id"] not in edited)
        or (p.row["type"] == "affected" and _file(p.row) not in touched)
    ]
    inside = {_file(p.row) for p in out if not str(p.row["id"]).startswith("module:")}
    out = [
        p for p in out if not (str(p.row["id"]).startswith("module:") and _file(p.row) in inside)
    ]
    out.sort(
        key=lambda p: (
            p.level,
            p.row["type"] != "route",
            str(p.row["id"]).startswith(("route:GET", "module:")),
        )
    )
    seen: set[str] = set()
    kept = []
    for p in out:
        keys = {p.at, f"{_file(p.row)}#{_name(p.row)}"}
        if not keys & seen:
            kept.append(p)
        seen |= keys
    return kept


def _first(places: list[Place]) -> list[Place]:
    """Three to show, from different files when they rank the same."""
    left, out = list(places), list[Place]()
    while left and len(out) < SHOWN:
        files = {_file(p.row) for p in out}
        same = [p for p in left if p.level == left[0].level]
        pick = next((p for p in same if _file(p.row) not in files), same[0])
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
    # Routes whose own code the PR changes. The reviewer only sees which URL runs it when the line
    # that registers the route is in the diff as GitHub shows it. The same file isn't enough.
    own = {str(x["id"]): x for x in changed if str(x["id"]).startswith("route:")}
    direct = {str(x["id"]): x for x in of("route") if _firm(x) and len(x["evidence"]) == 1}
    edited = {*own, *direct}
    inside = {i for i, x in {**own, **direct}.items() if code.shows(str(x["evidence"][0]))}
    # A route that changed itself isn't listed as a use, so it's added when it can't be seen.
    listed_routes = {str(x["id"]) for x in of("route")}
    unseen = [
        {**x, "type": "route", "evidence": x["evidence"][:1]}
        for i, x in own.items()
        if i not in inside and i not in listed_routes
    ]

    def target(x: JSON) -> JSON | None:
        """The changed code this place ends up using, named in the last line on the way."""
        if len(edits) == 1:
            return edits[0]
        line = code.lines.get(x["evidence"][-1], "")
        if IMPORTS.search(line):  # it may only name the file's other exports
            return None
        hit = {_name(e): e for e in edits if use.named(line, _name(e))}
        return next(iter(hit.values())) if len(hit) == 1 else None

    found = [_rank(x, target(x), code) for x in of("route") + of("affected") if x.get("evidence")]
    found += [_rank(x, own[str(x["id"])], code) for x in unseen]
    places = _places(found, touched, inside)
    mixed = len({_firm(p.row) for p in places}) > 1
    ids = {tuple(x["evidence"]): x for x in of("affected")}

    def place(p: Place) -> str:
        x = p.row
        via = ids.get(tuple(x["evidence"][1:])) if len(x["evidence"]) > 1 else None
        through = f", through {_tick(_name(via))}" if via else ""
        unsure = " (maybe)" if mixed and not _firm(x) else ""
        return f"- {_tick(_name(x))}{unsure}, {link(p.at)}{through}" + quoted(p.at, via or p.target)

    def quoted(ref: str, names: JSON | None) -> str:
        line = code.lines.get(ref)
        return (
            f": {_tick(clip(line, _name(names).split('.')[-1] if names else ''))}" if line else ""
        )

    def hop(ref: str, x: JSON | None) -> str:
        line = code.lines.get(ref)
        name = f" in {_said(x)}" if x is not None else ""
        return f"{link(ref)}{name}" + (f": {_tick(clip(line))}" if line else "")

    drawn: list[tuple[int, list[str]]] = []

    def chain(n: int, p: Place) -> list[str]:
        """How one place reaches the change: each hop with its line, from the change outward."""
        x, route = p.row, p.row["type"] == "route"
        aim = _said(p.target) if p.target is not None else "the changed code"
        unsure = "" if _firm(x) else " (maybe)"
        out = [f"**{n}. {_said(x)} {'runs' if route else 'uses'} {aim}**{unsure}", ""]
        steps = []
        if p.target is not None and p.target.get("evidence"):
            steps.append(f"{link(p.target['evidence'][0])}: {_said(p.target)}, changed in this PR")
        ev = list(x["evidence"])
        for k in range(len(ev) - 1, -1, -1):
            if k == 0 and route:
                line = code.lines.get(ev[0])
                said = f": {_tick(clip(line))}" if line else ""
                steps.append(f"{link(ev[0])}: registered as {_said(x)}{said}")
            else:
                steps.append(hop(ev[k], ids.get(tuple(ev[k:])) or (x if k == 0 else None)))
        same = (
            max(((m, sum(1 for _ in _common(steps, s))) for m, s in drawn), key=lambda t: t[1])
            if drawn
            else (0, 0)
        )
        drawn.append((n, steps))
        if same[1] >= 2 and same[1] < len(steps):
            out.append(f"Same path as {same[0]} up to step {same[1]}, then:")
            out += [f"{i}. {t}" for i, t in enumerate(steps, 1) if i > same[1]]
        else:
            out += [f"{i}. {t}" for i, t in enumerate(steps, 1)]
        if why := _maybe(x):
            out += ["", f"_Maybe:_ {why[0].upper()}{why[1:]}"]
        return [*out, ""]

    # 1. What the PR does and what it reaches, then the level with its reasons
    uses: dict[str, int] = {}
    for p in places:
        if p.target is not None:
            uses[p.target["id"]] = uses.get(p.target["id"], 0) + 1
    title = _headline(edits, gone, deleted, models, edited, rules, code, uses, risk)
    routes = {str(x["id"]) for x in of("route") if _firm(x)} | edited
    new_ids = {str(x["id"]) for x in edits if _new(x, code)}
    out = [
        "### What this pull request changes",
        "",
        _summary(edits, new_ids, deleted, gone, models, edited, places, len(routes), title),
        "",
        *_reasons(risk, rules, len(routes), of("command"), link),
        "",
    ]
    items = _items(
        edits,
        gone,
        deleted,
        models,
        inside | set(own),
        rules,
        code,
        places,
        of("unknown"),
        of("hub"),
        link,
    )
    out += _table(items)

    wide = of("hub")
    if wide:  # the engine counts these callers and doesn't list them
        at = [e for x in rules.get("truncated-impact", []) for e in x.get("evidence") or []]
        for x in wide[:SHOWN]:
            count = re.search(r": (\d+) callers", str(x["message"]))
            where = next((f" ({link(e)})" for e in at if e.startswith(f"{_file(x)}:")), "")
            out.append(
                f"This change reaches {_tick(_name(x))}{where}, which "
                f"has {count[1] if count else 'many'} callers. That's too many for Evident to list."
            )
        out.append("")

    # 2. Where it reaches, hop by hop, so nobody has to open a file to follow it
    check, behind = _check(gone, rules, places, code)
    shown = _first(behind or places)
    if shown:
        out += ["### Where the change reaches", ""]
        for n, p in enumerate(shown, 1):
            out += chain(n, p)

    # 3. What to look at before approving, each with the line it rests on
    lines = [f"  - {place(p)[2:]}" for p in behind[:SHOWN]]
    if "dangling-reference" in rules and not gone:
        refs = list(dict.fromkeys(rules["dangling-reference"][0].get("evidence") or []))[:SHOWN]
        lines = [f"  - {link(e)}{quoted(e, None)}" for e in refs]
    todo: list[str] = []
    checks = [c for c in (check, _migration(models, schemaless, rules)) if c]
    specific = bool(checks)
    for i, c in enumerate(checks):
        todo.append(f"- [ ] **Check:** {c}.")
        if i == 0:
            todo += lines
    if not specific:
        both = {**own, **direct}
        charted = {str(p.row["id"]) for p in shown}
        for r in sorted(edited)[:SHOWN]:
            if r.endswith(" (layout)") or r not in both or r in charted:
                continue
            todo.append(
                f"- [ ] {_tick(r[6:])} runs this code directly "
                f"({link(str(both[r]['evidence'][0]))}), so its response is where a mistake shows."
            )
    sure = [p for p in places if _firm(p.row)]
    if sure and not specific:  # a specific check already says what to look at
        more = ", and the full list below" if len(places) > SHOWN else ""
        todo.append(
            (
                f"- [ ] Read the {_plural(len(sure), 'place')} the change reaches (above{more}). "
                "Each one runs the changed code, so a mistake shows up there."
            )
            if len(sure) > 1
            else f"- [ ] Read the place the change reaches (above{more}). "
            "It runs the changed code, so a mistake shows up there."
        )
    if doubt := [p for p in places if not _firm(p.row)]:
        look = ", ".join(link(p.at) for p in doubt[:SHOWN])
        todo.append(
            f"- [ ] Evident couldn't confirm {_plural(len(doubt), 'more use' if sure else 'use')}: "
            f"{_maybe(doubt[0].row)} "
            f"Look at {'it' if len(doubt) == 1 else 'them'} yourself: {look}"
            + (f" and {len(doubt) - SHOWN} more." if len(doubt) > SHOWN else ".")
        )
    unread = [f for f in _unread(rules)[0] if not TEST.search(f)]
    if unread or _unread(rules)[1]:
        todo.append(f"- [ ] Review by hand what Evident didn't read: {_unread_said(rules)}.")
    if todo:
        out += ["### Before you approve", "", *todo, ""]
    out += [STANCE, ""]

    # 4. Folded: the rest
    if len(places) > SHOWN:
        listed = [place(p) for p in places[:LISTED]]
        if len(places) > LISTED:
            listed.append(f"- {len(places) - LISTED} more aren't listed here")
        out += _fold(f"All {len(places)} places", listed)
    if path := _path(shown, places, ids):
        out += _fold("Path", path)
    limits = []
    if deleted and any(
        "deleted, with no" in x["message"] for x in rules.get("unknown-dependents", [])
    ):
        limits.append(
            f"This PR deletes {_tick(deleted[0])}. Evident found no use of it, but one may exist."
        )
    limits += _limits(of("unknown"), of("external"), rules, link)
    if unsure := sum(not _firm(p.row) for p in places):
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
    # 5. A note on each changed definition used outside the PR, on a line the diff shows
    notes: list[tuple[int, Inline]] = []
    for x in edits:
        mine = [p for p in places if p.target is x]
        ref = str((x.get("evidence") or [""])[0])
        file, _, span = ref.rpartition(":")
        if not mine or not span.split("-")[0].isdigit():
            continue
        a, _, b = span.partition("-")
        lo, hi = int(a), int(b or a)
        anchor: int | None = next(
            (max(lo, top) for top, end in code.visible.get(file, ()) if top <= hi and end >= lo),
            None,
        )
        if anchor is None:
            continue
        sure = [p for p in mine if _firm(p.row)]
        lead = (
            f"**{_said(x)} is used outside this PR in {_plural(len(sure), 'place')}**"
            if sure
            else f"**{_said(x)} may be used outside this PR in {_plural(len(mine), 'place')}**"
        )
        said = [lead, ""]
        for p in mine[:SHOWN]:
            line = code.lines.get(p.at)
            quote_ = f": {_tick(clip(line))}" if line else ""
            maybe = " (maybe)" if not _firm(p.row) else ""
            said.append(f"- {_said(p.row)}{maybe}, {link(p.at)}{quote_}")
        if len(mine) > SHOWN:
            said.append(f"- and {len(mine) - SHOWN} more, listed in the comment on this PR")
        if check and any(q.target is x for q in behind):
            said += ["", f"**Check:** {check}."]
        else:
            said += ["", "A mistake in this code shows up in these places first."]
        notes.append((-len(sure) * 10 - len(mine), Inline(file, anchor, "\n".join(said))))
    notes.sort(key=lambda n: n[0])
    inline = tuple(n for _, n in notes[:5])
    return Comment(
        title.replace("`", "")[:250], body, bool(places or wide or specific), risk, inline
    )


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

    ids = [str(x["id"]) for x in edits]  # a method says more than its class
    edits = [x for x in edits if not any(i.startswith(f"{x['id']}.") for i in ids)]
    edits.sort(key=lambda x: (-uses.get(x["id"], 0), x["id"] not in code.values))

    def label(x: JSON) -> str:
        old, now = code.values.get(x["id"], (None, None))
        value = f" ({_tick(old)} → {_tick(now)})" if old and now and old != now else ""
        return ("the " if _name(x) == "default" else "") + _said(x) + value

    was = [x for x in edits if not _new(x, code)]
    added = [x for x in edits if _new(x, code)]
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
    gone: list[JSON], rules: dict[str, list[JSON]], places: list[Place], code: Code
) -> tuple[str, list[Place]]:
    """What follows by logic from this change, with the places it's about. Empty when nothing
    specific does: a general "still works" tells a reviewer nothing."""
    if gone:
        return f"nothing still calls {_tick(str(gone[0]['id'])[6:])}, which this PR removes", []
    if "dangling-reference" in rules:
        return f"this code still uses {_tick(_dangling(rules))}, which this PR removes", []
    for p in places:
        x = p.target
        if x is None or p.tier or not _constant(x) or not _firm(p.row):
            continue
        old, new = code.values.get(x["id"], (None, None))
        if not old or not new or old == new:
            continue
        name = _name(x)
        behind = [q for q in places if q.target is x and not q.tier and _firm(q.row)]

        def lasting(q: Place, name: str = name) -> bool:
            line = code.lines.get(q.at, "")
            return use.equality(line, name) and use.kept(line, _file(q.row), _name(q.row))

        if kept := [q for q in behind if lasting(q)]:
            return (
                f"anything cached or stored with {_tick(name)} {_tick(old)} won't match "
                f"{_tick(new)}, so it won't be reused after this change",
                kept,
            )
        if use.COMPARE in p.how:
            does = "compares against"
        else:
            does = "looks something up by" if use.LOOKUP in p.how else "branches on"
        return f"this code {does} {_tick(name)}, now {_tick(new)} instead of {_tick(old)}", behind
    return "", []


def _clients(edited: set[str]) -> str:
    names = [_tick(r[6:]) for r in sorted(edited) if not r.endswith(" (layout)")]  # nobody calls it
    if not names:
        return ""
    n = len(names)
    if n > SHOWN:
        names = [*names[: SHOWN - 1], f"{len(names) - SHOWN + 1} other routes"]
    return f"the clients of {_and(names)}. This PR changes the code behind " + (
        "it" if n == 1 else "them"
    )


def _migration(models: list[str], schemaless: frozenset[str], rules: dict[str, list[JSON]]) -> str:
    migrated = any("migration(s) changed" in x["message"] for x in rules.get("database-impact", []))
    needs = [_tick(m[6:]) for m in models if m not in schemaless]
    if not needs or migrated:
        return ""
    if len(needs) > SHOWN:
        needs = [*needs[: SHOWN - 1], f"{len(needs) - SHOWN + 1} other models"]
    one = len(needs) == 1
    return (
        f"whether {_and(needs)} {'needs' if one else 'need'} a migration. "
        f"The model{'' if one else 's'} changed, and this PR has no migration"
    )


@dataclass(frozen=True)
class Item:
    """One row of the table."""

    what: str
    value: str
    used: str


def _items(
    edits: list[JSON],
    gone: list[JSON],
    deleted: list[str],
    models: list[str],
    edited: set[str],
    rules: dict[str, list[JSON]],
    code: Code,
    places: list[Place],
    unknown: list[JSON],
    hubs: list[JSON],
    link: Any,
) -> list[Item]:
    """Every changed item, the ones a reviewer should see first on top."""
    out = [
        Item(f"{_tick(str(x['id'])[6:])}", "route removed", "its clients, outside this repo")
        for x in gone
    ]
    for x in rules.get("dangling-reference", []):
        n = len(set(x.get("evidence") or []))
        name = _tick(_dangling({"dangling-reference": [x]}))
        out.append(Item(name, "removed, still used", _plural(n, "place") if n else "yes"))
    wide = {x["id"]: re.search(r": (\d+) callers", str(x["message"])) for x in hubs}
    vague = any(p.target is None for p in places)
    new = {x["id"] for x in edits if _new(x, code)}
    unused = new | {x["id"] for x in unknown if x["attrs"]["reason"] == "unknown-dependents"}
    ids = [str(x["id"]) for x in edits]

    def used(x: JSON) -> tuple[int, int, str]:
        mine = [p for p in places if p.target is x]
        sure = sum(_firm(p.row) for p in mine)
        maybe = len(mine) - sure
        if x["id"] in wide:
            many = wide[x["id"]]
            return 0, -999, f"{many[1]} callers" if many else "many callers"
        if sure:
            said = ("at least " if vague else "") + _plural(sure, "place")
            said += f", maybe {maybe} more" if maybe else ""
        elif maybe:
            said = f"maybe {_plural(maybe, 'place')}"
        elif x["id"] in unused:
            said = "none found"
        elif vague:
            said = "not sure"
        else:  # the engine names changed code nothing uses, so this is used somewhere it changed
            said = "in files this PR changes"
        return -sum(not p.tier for p in mine), -len(mine), said

    rows = []
    for x in edits:
        # A method says more than its class, unless the class is what's used.
        if any(i.startswith(f"{x['id']}.") for i in ids) and not any(p.target is x for p in places):
            continue
        old, now = code.values.get(x["id"], (None, None))
        ref = (x.get("evidence") or [""])[0]
        value = _what(x, x["id"] in new, old, now, ref)
        where = link(ref).replace(f":{ref.rpartition(':')[2].split('-')[0]}]", "]") if ref else ""
        what = _said(x) + (f" in {where or _tick(_short(_file(x)))}")
        decisive, count, said = used(x)
        valued = bool(old and now and old != now)
        rows.append(((x["id"] in new, decisive, count, not valued), Item(what, value, said)))
    rows.sort(key=lambda r: r[0])
    top = [i for k, i in rows if not k[0] and k[2]]
    quiet = [i for k, i in rows if not k[0] and not k[2]]
    names = {_name(x) for x in edits}
    out += top
    out += [
        Item(f"{_tick(m[6:])}", "model edited", "not sure") for m in models if m[6:] not in names
    ]
    out += [
        Item(f"{_tick(r[6:])}", "route's own code edited", "its clients, outside this repo")
        for r in sorted(edited)
    ]
    none = any("deleted, with no" in x["message"] for x in rules.get("unknown-dependents", []))
    out += quiet
    out += [Item(_tick(d), "deleted", "none found" if none else "not sure") for d in deleted]
    return out + [i for k, i in rows if k[0]]


def _common(a: list[str], b: list[str]) -> list[str]:
    out = []
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        out.append(x)
    return out


def _kind(x: JSON) -> str:
    return KIND.get(str(x.get("message", "")).split(" ")[0], "definition")


def _what(x: JSON, new: bool, old: str | None, now: str | None, ref: str) -> str:
    """What happened to one changed symbol, in words."""
    if old and now and old != now:
        return f"{_tick(old)} → {_tick(now)}"
    a, _, b = ref.rpartition(":")[2].partition("-")
    lines = f", lines {a} to {b}" if b and b != a else f", line {a}" if a.isdigit() else ""
    return f"{'new' if new else 'edited'} {_kind(x)}{lines}"


def _maybe(x: JSON) -> str:
    """Why the engine only says a use is possible, or nothing when it's firm."""
    if _firm(x):
        return ""
    kind, _, said = str((x.get("attrs") or {}).get("reason") or "").partition(": ")
    if kind not in MAYBE or not said:
        return "Evident can't tell whether the changed part is what runs there."
    return MAYBE[kind].format(_plain(said)) + "."


def _summary(
    edits: list[JSON],
    new: set[str],
    deleted: list[str],
    gone: list[JSON],
    models: list[str],
    edited: set[str],
    places: list[Place],
    reached: int,
    title: str,
) -> str:
    """What the PR does and what it reaches, in two sentences of counts and names."""
    files = {_file(x) for x in edits}
    kinds: dict[str, list[int]] = {}
    for x in edits:
        kinds.setdefault(_kind(x), [0, 0])[x["id"] in new] += 1
    did: list[str] = []
    for i, verb in ((0, "Edits"), (1, "adds")):
        parts = [_plural(n[i], k) for k, n in kinds.items() if n[i]]
        if parts:
            did.append(f"{verb if not did else verb.lower()} {_and(parts)}")
    if deleted:
        names = [_tick(d) for d in deleted]
        did.append(
            f"deletes {_and(names) if len(names) <= SHOWN else _plural(len(names), 'definition')}"
        )
    if gone:
        did.append(f"removes {_plural(len(gone), 'route')}")
    if models:
        did.append(f"changes {_plural(len(models), 'model')}")
    if not did and edited:
        did.append(f"changes {_plural(len(edited), 'route')}")
    if not did:  # nothing named changed: the headline says what did
        return f"{title}." + (f" {_reach(places, reached)}" if places else "")
    first = _and(did)
    first = first[0].upper() + first[1:]
    if files:
        first += f", in {_plural(len(files), 'file')}"
    return f"{first}. {_reach(places, reached)}"


def _reach(places: list[Place], reached: int) -> str:
    sure = sum(_firm(p.row) for p in places)
    maybe = len(places) - sure
    if not places:
        then = "Evident found no use of the changed code outside this PR."
    else:
        then = (
            f"Outside this PR, the changed code is used in {_plural(sure, 'place')}"
            + (f", and maybe in {maybe} more" if maybe else "")
            if sure
            else f"Outside this PR, the changed code may be used in {_plural(maybe, 'place')}"
        )
        runs = "route runs" if reached == 1 else "routes run"
        then += f", and {reached} {runs} it." if reached else "."
    return then


def _table(items: list[Item]) -> list[str]:
    if not items:
        return []
    head = ["Changed", "What changed", "Used outside this PR"]

    def row(i: Item) -> str:
        cells = [i.what, i.value or "-", i.used]
        return "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", c) for c in cells) + " |"

    top = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    out = [*top, *(row(i) for i in items[:ROWS]), ""]
    if rest := items[ROWS:]:
        out += _fold(f"{_plural(len(rest), 'more changed item')}", [*top, *(row(i) for i in rest)])
    return out


def _path(shown: list[Place], places: list[Place], ids: dict[tuple[str, ...], JSON]) -> list[str]:
    """The evidence as a diagram: from the changed code to the places above and their callers."""
    nodes: dict[str, str] = {}
    edges: dict[tuple[str, str], str] = {}

    def text(said: str) -> str:
        said = re.sub(r"[`\r\n]", "'", said).replace("#", "#35;").replace('"', "#quot;")
        return '"' + said.replace("<", "#lt;").replace(">", "#gt;") + '"'

    def steps(p: Place) -> list[tuple[str, str, str, bool]]:
        """Each caller on the way out: its key, its name, the line it uses the last one on."""
        chain = [str(e) for e in p.row["evidence"]]
        out = []
        for i in range(len(chain) - 1, -1, -1):
            row = p.row if i == 0 else ids.get(tuple(chain[i:]))
            file = chain[i].rpartition(":")[0]
            key, name = (str(row["id"]), _name(row)) if row else (file, _short(file))
            out.append((key, name, chain[i], _firm(row or p.row)))
        return out

    def add(p: Place) -> None:
        root = str(p.target["id"]) if p.target else "changed"
        way = steps(p)
        if len(nodes) + len({k for k in (root, *(w[0] for w in way)) if k not in nodes}) > NODES:
            return
        nodes.setdefault(root, f"{_name(p.target)} (changed)" if p.target else "the changed code")
        last = root
        for key, name, ref, sure in way:
            nodes.setdefault(key, name)
            if key != last:
                file, _, at = ref.rpartition(":")
                where = text(f"{_short(file)}:{at.split('-')[0]}")
                edges.setdefault((last, key), f"{'-->' if sure else '-.->'}|{where}|")
            last = key

    for p in shown:
        add(p)
    for p in sorted(places, key=lambda p: len(p.row["evidence"])):  # who calls those
        rest = ids.get(tuple(p.row["evidence"][1:]))
        if rest is not None and str(rest["id"]) in nodes:
            add(p)
    if not edges:
        return ["The way to these places is too long to draw."] if shown and not nodes else []
    number = {key: f"n{i}" for i, key in enumerate(nodes, 1)}
    return [
        "```mermaid",
        "flowchart TD",
        *(f"  {number[k]}[{text(v)}]" for k, v in nodes.items()),
        *(f"  {number[a]} {how} {number[b]}" for (a, b), how in edges.items()),
        "```",
    ]


def _reasons(
    risk: str,
    rules: dict[str, list[JSON]],
    routes: int,
    commands: list[JSON],
    link: Any = None,
) -> list[str]:
    """The main reason in a sentence, then the others as phrases, each with a line behind it."""
    if risk == "LOW":
        return ["**Risk: LOW.** No existing code that runs changed."]
    scripts = "importing or running "
    ran = dict.fromkeys(str(x["id"]).split(":", 1)[1] for x in commands)
    run = sorted(ran, key=lambda c: (c.startswith(scripts), bool(DEPLOY.search(c))))
    may = "may " if commands and not any(_firm(x) for x in commands) else ""
    command = _tick(run[0].removeprefix(scripts)) if run else "a command or script"
    if len(run) > 1:
        command = f"{len(run)} commands or scripts"
    kinds = {"auth": "login", "payments": "payments"}
    paths = " ".join(str(x["message"]) for x in rules.get("sensitive-service", []))
    sensitive = [word for kind, word in kinds.items() if f"{kind} code path" in paths]
    fill = {
        "routes": f"{routes} routes run" if routes != 1 else "1 route runs",
        "commands": f"{command} {may}{'run' if may or len(run) > 1 else 'runs'}",
        "sensitive": _and(sensitive or ["a sensitive service"]),
        "unread": _unread_said(rules),
    }
    level: dict[str, int] = {}
    for rule, xs in rules.items():
        ranks = [LEVELS.get(x["attrs"].get("level", risk), 9) for x in xs]
        level[rule] = min(ranks)
    order = [r for r in (*FOUND, *LIMITS) if level.get(r, 9) < LEVELS["LOW"]]
    order.sort(key=lambda r: level[r])
    said = [{**FOUND, **LIMITS}[r].format(**fill) for r in order]
    if order and order[0] in MAIN:
        said[0] = MAIN[order[0]]
    if link is not None:
        for i, rule in enumerate(order):
            ev = next((e for x in rules[rule] for e in x.get("evidence") or []), None)
            if ev and re.search(r":\d", ev):
                said[i] += f" ({link(ev)})"
    if not said:
        return [f"**Risk: {risk}.** The check run has the details."]
    if len(said) == 1:
        return [f"**Risk: {risk}**, because {said[0]}."]
    return [f"**Risk: {risk}**, mainly because {said[0]}.", "", f"Also: {' · '.join(said[1:])}"]


def _unread_said(rules: dict[str, list[JSON]]) -> str:
    """How many changed files weren't read, and what kind they are. Test files don't count."""
    files, more = _unread(rules)
    files = [f for f in files if not TEST.search(f)]
    n = len(files) + more
    if not n:
        return "part of this change wasn't analysed"
    found = [next((kind for kind, is_it in KINDS if is_it.search(f)), "other") for f in files]
    kinds = [k for k in (*(k for k, _ in KINDS), "other") if k in found]
    if more and "other" not in kinds:  # the engine only counted these
        kinds.append("other")
    what = f" ({_and(kinds)} file{'' if n == 1 else 's'})" if kinds != ["other"] else ""
    return f"{_plural(n, 'changed file')} {'was' if n == 1 else 'were'}n't read{what}"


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
