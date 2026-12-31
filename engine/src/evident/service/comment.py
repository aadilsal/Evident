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
FOOTER = "---\n\n- [ ] Changed what I reviewed\n- [ ] Already knew\n- [ ] False alarm"
EMOJI = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢"}
ENTRIES = 5  # entry points in the table before the rest are folded
STORED = {"model", "table", "collection", "cache"}
ORDER = {"route": 0, "command": 1, "startup": 2, "data": 3}

KIND = {"binding": "value", "function": "function", "class": "class", "method": "method"}
IMPORTS = re.compile(r"^\s*(import|from|export)\b|\brequire\(|^[\w$]+,?$")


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


def _few(items: list[str]) -> str:
    """Up to three, then how many more; "none" when there are none."""
    if not items:
        return "none"
    more = [f"{len(items) - SHOWN} more"] if len(items) > SHOWN else []
    return _and(items[:SHOWN] + more)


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

    # What the PR does, for the check run's title
    uses: dict[str, int] = {}
    for p in places:
        if p.target is not None:
            uses[p.target["id"]] = uses.get(p.target["id"], 0) + 1
    title = _headline(edits, gone, deleted, models, edited, rules, code, uses, risk)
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
    wide = of("hub")
    check, behind = _check(gone, rules, places, code)
    checks = [c for c in (check, _migration(models, schemaless, rules)) if c]
    specific = bool(checks)
    shown = _first(behind or places)

    def names(x: JSON) -> list[str]:
        """The functions between the changed code and this entry point, from the change out."""
        ev = list(x.get("evidence") or [])
        out = [_name(t)] if (t := target(x) if ev else None) is not None else []
        for k in range(len(ev) - 1, 0, -1):
            step = ids.get(tuple(ev[k:]))
            # Unnamed on the way: the file it's in, so a longer way never reads as "directly".
            said = _name(step) if step is not None else _short(str(ev[k]).rpartition(":")[0])
            if said not in out:
                out.append(said)
        if len(ev) == 1 and x.get("type") == "command":  # module code that runs on import
            out.append(_short(str(ev[0]).rpartition(":")[0]))
        return out

    entries = _entries(of, rules, own, models, code, names)
    away = [e for e in entries if not e.seen]
    others = [p for p in places if p.row["type"] != "route"]
    follow = _unfollowed(of("unknown"), of("external"), rules, link)
    doubt = sum(not _firm(p.row) for p in places)
    if doubt:
        follow.insert(
            0, f"whether the changed part runs in the {_plural(doubt, 'place')} marked maybe"
        )
    cut = bool(wide or "truncated-impact" in rules)
    level = f"{EMOJI.get(risk, '🟡')} {risk}"
    lines = [f"  - {place(p)[2:]}" for p in behind[:SHOWN]]
    if "dangling-reference" in rules and not gone:
        refs = list(dict.fromkeys(rules["dangling-reference"][0].get("evidence") or []))[:SHOWN]
        lines = [f"  - {link(e)}{quoted(e, None)}" for e in refs]

    if not away and not others and not specific and not wide:
        # Case A: everything the change reaches is already on the reviewer's screen
        near = [e for e in entries if e.seen]
        if near:
            who = _and(
                [e.label + (f" ({link(e.at)})" if e.at else "") for e in near[:SHOWN]]
                + ([f"{len(near) - SHOWN} more"] if len(near) > SHOWN else [])
            )
            which = "which this PR edits" if all(e.edits for e in near) else "which the diff shows"
            verb = "uses" if len(near) == 1 else "use"
            text = (
                f"{level}: only {who}, {which}, {verb} the changed code. "
                "Evident found nothing else it reaches."
            )
        else:
            text = f"{level}: Evident found nothing outside this PR that uses the changed code."
        out = [
            f"{text} (Couldn't follow: {_few(follow)}.)",
            "",
        ]
        valued = _values(edits, code)
        if valued:
            out[0:0] = [valued, ""]
        body = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
        return Comment(
            title.replace("`", "")[:250], body, bool(places or wide or specific), risk, ()
        )

    # Case B: 1. how careful to be, and where
    if away:
        top = f"this change reaches {_plural(len(away), 'entry point')} outside this PR"
    elif others or places:
        users = others or places
        top = (
            f"this change {'is' if any(_firm(p.row) for p in users) else 'may be'} used in "
            f"{_plural(len(users), 'place')} outside this PR, and Evident found no entry point "
            "among them"
        )
    elif wide:
        top = "this change reaches code with too many callers for Evident to list"
    else:
        top = "Evident found something specific to check"
    out = [f"### {level}: {top}", ""]
    if valued := _values(edits, code):
        out += [valued, ""]
    # 2. what could break if the change is wrong
    rows_ = [(e.label, _via(e.via), link(e.at) if e.at else "-") for e in away]
    if not away:
        rows_ = [
            (_said(p.row) + ("" if _firm(p.row) else " (maybe)"), _via(names(p.row)), link(p.at))
            for p in (others or places)
        ]
    cols = ["Entry point" if away else "Used by", "Reached through", "Line"]
    if rows_:
        out += [
            "**What could break if this change is wrong**",
            "",
            *_grid(cols, rows_[:ENTRIES]),
            "",
        ]
    if len(rows_) > ENTRIES:
        out += _fold(f"{len(rows_) - ENTRIES} more", _grid(cols, rows_[ENTRIES:]))
    for x in wide[:SHOWN]:  # the engine counts these callers and doesn't list them
        count = re.search(r": (\d+) callers", str(x["message"]))
        out += [
            f"It also reaches {_tick(_name(x))}, which has "
            f"{count[1] if count else 'many'} callers, too many for Evident to list.",
            "",
        ]
    # 3. what to check, only when something specific follows from the change
    if checks:
        out += ["**Before you approve:**", ""]
        for i, c in enumerate(checks):
            out.append(f"- [ ] {c[0].upper()}{c[1:]}.")
            if i == 0:
                out += lines
        out.append("")
    # 4. why trust it
    out += [f"**How far Evident looked:** {_looked(rules, code, follow, cut, bool(away))}", ""]
    # 5. the proof, folded
    if path := _path(shown, places, ids):
        out += _fold("Execution path", path)
    if places:
        listed = [place(p) for p in places[:LISTED]]
        if len(places) > LISTED:
            listed.append(f"- {len(places) - LISTED} more aren't listed here")
        out += _fold(f"Every affected function ({len(places)})", listed)
    if items:
        out += _fold("What changed", _table(items))
    if len(follow) > SHOWN:
        out += _fold("Everything Evident couldn't follow", [f"- {x}" for x in follow])
    if rules:
        said_ = []
        for x in of("risk"):
            message = str(x["message"]).removeprefix(f"[{x['attrs'].get('level')}] ")
            message = message.removeprefix(f"{x['attrs']['rule']}: ")
            proof = ", ".join(link(e) for e in (x.get("evidence") or [])[:SHOWN])
            said_.append(
                f"- `{x['attrs']['rule']}` ({x['attrs'].get('level', risk)}): {_plain(message)}"
                + (f" ({proof})" if proof else "")
            )
        said_ += ["", f"[What each rule means]({RULES_URL})"]
        out += _fold("Rules behind the level", said_)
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


@dataclass(frozen=True)
class Entry:
    """Where the change leaves the code: a route, a command, start-up code or stored data."""

    kind: str
    label: str  # markdown
    at: str  # its line
    via: tuple[str, ...]  # the functions between the changed code and it, from the change out
    seen: bool  # its line is in the diff as GitHub shows it, or this PR edits it
    edits: bool  # this PR edits it
    sure: bool


def _entries(
    of: Any, rules: dict[str, list[JSON]], own: dict[str, JSON], models: list[str], code: Code,
    names: Any,
) -> list[Entry]:  # fmt: skip
    out: dict[str, Entry] = {}

    def add(key: str, e: Entry) -> None:
        if key not in out or (e.sure and not out[key].sure):
            out[key] = e

    def first(x: JSON) -> str:
        return str((x.get("evidence") or [""])[0])

    for x in of("route"):
        i, at = str(x["id"]), first(x)
        label = _tick(i[6:]) + ("" if _firm(x) else " (maybe)")
        add(
            i,
            Entry(
                "route", label, at, tuple(names(x)), code.shows(at) or i in own, i in own, _firm(x)
            ),
        )
    for i, x in own.items():
        if i not in out:
            add(i, Entry("route", _tick(i[6:]), first(x), (), True, True, True))
    for x in of("command"):
        i, at = str(x["id"]), first(x)
        name = i.split(":", 1)[-1]
        file = name.removeprefix("importing or running ")
        how = "imported or run directly" if file != name else "command"
        label = f"{_tick(file)} ({how})" + ("" if _firm(x) else " (maybe)")
        add(i, Entry("command", label, at, tuple(names(x)), code.shows(at), False, _firm(x)))
    for x in rules.get("startup-impact", []):
        for at in x.get("evidence") or []:
            file = str(at).rpartition(":")[0]
            label = f"start-up of {_tick(_short(file))}"
            add(
                f"startup:{file}",
                Entry("startup", label, str(at), (), code.shows(str(at)), False, True),
            )
    for x in of("touches"):
        i, at = str(x["id"]), first(x)
        kind, _, name = str(x["message"]).partition(" ")
        if kind not in STORED:  # what the change calls or reads, not where it's stored
            continue
        mine = i in models
        add(
            i,
            Entry(
                "data",
                f"{_tick(name or i)} ({kind})",
                at,
                tuple(names(x)),
                code.shows(at) or mine,
                mine,
                True,
            ),
        )
    return sorted(out.values(), key=lambda e: (not e.sure, ORDER[e.kind]))


def _via(names: list[str] | tuple[str, ...]) -> str:
    """The shortest way from the changed code, at most two steps: the rest is an ellipsis."""
    if not names:
        return "directly"
    said = [_tick(n) for n in names]
    return " → ".join(said) if len(said) <= 2 else f"{said[0]} → … → {said[-1]}"


def _grid(head: list[str], rows: list[tuple[str, str, str]]) -> list[str]:
    def row(cells: tuple[str, ...] | list[str]) -> str:
        return "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", c) for c in cells) + " |"

    return [row(head), "|" + " --- |" * len(head), *(row(r) for r in rows)]


def _values(edits: list[JSON], code: Code) -> str:
    """A changed constant's old and new value, where a reviewer sees it first."""
    said = []
    for x in edits:
        old, now = code.values.get(x["id"], (None, None))
        if old and now and old != now:
            said.append(f"{_said(x)}: {_tick(old)} → {_tick(now)}")
    return " · ".join(said[:SHOWN])


def _unfollowed(
    unknown: list[JSON], external: list[JSON], rules: dict[str, list[JSON]], link: Any
) -> list[str]:
    """Each thing the analysis couldn't follow, short, with its line."""
    out: list[str] = []
    for x in unknown:
        at = f" ({link(x['evidence'][0])})" if x.get("evidence") else ""
        if x["attrs"]["reason"] == "unknown-dependents":
            out.append(f"what uses {_tick(_name(x))}{at}")
        else:
            what = " ".join(str(x["message"]).split("  [")[0].split(" ")[2:])
            out.append(f"a call in {_tick(_name(x))}" + (f" to {_tick(what)}" if what else "") + at)
    for x in rules.get("unknown-path", []):
        for n, short, _method in re.findall(
            r"(\d+) call\(s\) to \.(\S+)\(\) in .+? may run ([^\s;]+?)(?=[;.] |[;.]?$)",
            x["message"],
        ):
            out.append(
                f"{_plural(int(n), 'call')} to {_tick(f'.{short}()')} on objects of unknown type"
            )
        if "handed to middleware" in x["message"]:
            at = f" ({link(x['evidence'][0])})" if x.get("evidence") else ""
            out.append(f"the routes behind `use()`{at}")
    for x in rules.get("truncated-impact", []):
        if "past " in x["message"]:
            out.append(f"callers past {_split(x['message'].split('past ')[-1])}")
        elif ": " in x["message"]:
            hubs = re.sub(r" \(\d+ callers\)", "", x["message"].split(": ")[-1])
            out.append(f"every caller of {_split(hubs)}")
    if any("Angular templates" in x["message"] for x in rules.get("unknown-dependents", [])):
        out.append("Angular templates")
    if any("deleted, with no" in x["message"] for x in rules.get("unknown-dependents", [])):
        out.append("uses of the deleted code from outside the repository")
    for x in external:
        out.append(f"the applications that install {_tick(str(x['id']).split(':', 1)[1])}")
    for x in rules.get("low-coverage", []):
        if "hunks mapped" in x["message"]:
            at = f" ({link(x['evidence'][0])})" if x.get("evidence") else ""
            out.append(f"edits outside any function{at}")
        if found := re.search(r"(\d+) changed file\(s\) in languages", x["message"]):
            out.append(f"{_plural(int(found[1]), 'file')} in a language Evident doesn't read")
    files, more = _unread(rules)
    out += [f"{_tick(f)} (not read)" for f in files if not TEST.search(f)]
    if more:
        out.append(f"{_plural(more, 'more changed file')} (not read)")
    return out


def _looked(
    rules: dict[str, list[JSON]], code: Code, follow: list[str], cut: bool, found: bool
) -> str:
    """How far the analysis went, from what it did on this PR: no percentages."""
    parts = []
    if code.files:
        files, more = _unread(rules)
        skipped = {f for f in code.files if TEST.search(f) or f in files}
        n = len(code.files)
        read = max(0, n - len(skipped) - more)
        tests = sum(1 for f in code.files if TEST.search(f))
        why = [_plural(tests, "test file")] if tests else []
        if n - read - tests:
            why.append(f"{n - read - tests} Evident doesn't read")
        parts.append(
            f"read {read} of {_plural(n, 'changed file')}" + (f" ({_and(why)})" if why else "")
        )
    parts.append("followed imports, calls, route registrations and model use from the changed code")
    if cut:
        parts.append("stopped following callers where there were too many")
    else:
        parts.append(f"found no {'other ' if found else ''}entry points")
    parts.append(f"couldn't follow: {_few(follow)}")
    said = "; ".join(parts)
    return said[0].upper() + said[1:] + "."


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


NOTHING = "Evident found no use of this change outside the PR. The Evident check has the details."
