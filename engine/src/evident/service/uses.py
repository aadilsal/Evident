"""What a line does with a changed name: decide something by it, use it, or only show it.
Read from the line's text, so it orders places for a reviewer and never drops one."""

from __future__ import annotations

import re

COMPARE, LOOKUP, BRANCH = "compare", "lookup", "branch"
_STRING = re.compile(r"""[A-Za-z]{0,2}("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`)""")
_FINDS = re.compile(
    r"^_*((?:get|find|lookup|fetch|load|has|exists|contains|includes|read|query|select)"
    r"(?=[A-Z_]|$)|getattr|getenv|\w*[kK]ey$)"
)
_STORES = re.compile(r"(?i)cache|store|storage|redis|session")
_WRITES = re.compile(r"^(set|put|add|delete|remove|save|setItem|removeItem)$")
_APP = re.compile(r"(?i)(^|\.)(app|router|api|server|bp|blueprint|\w*_router|\w*_bp)$")
_PRINTS = re.compile(r"\b(print|console\.\w+|log(ger|ging)?\.\w+|echo)\(")
_IF = re.compile(r"\b(if|elif|while|assert|switch|case|when)\b\s*")


def named(line: str, name: str) -> bool:
    return bool(re.search(_word(name), line))


def _word(name: str) -> str:
    return rf"(?<![\w$]){re.escape(name.split('.')[-1])}(?![\w$])"


def _conditions(text: str) -> list[str]:
    out = []
    for m in _IF.finditer(text):
        rest = text[m.end() :]
        if rest.startswith("(") and not text.endswith(":"):  # JS: what follows isn't the condition
            depth = 0
            for i, c in enumerate(rest):
                depth += (c == "(") - (c == ")")
                if depth == 0:
                    rest = rest[: i + 1]
                    break
        out.append(re.split(r"\s+else\b|:(?=\s|$)", rest)[0])
    if tern := re.search(r"([^=(,]*?)\s\?\s.*\s:\s", text):
        out.append(tern[1])
    return out


def _call(text: str, at: int) -> str:
    """The function the text at `at` is an argument of, as written."""
    depth = 0
    for i in range(at - 1, -1, -1):
        if text[i] in ")]}":
            depth += 1
        elif text[i] in "([{":
            if depth == 0:
                found = re.search(r"[\w$.]+$", text[:i]) if text[i] == "(" else None
                return found[0] if found else ""
            depth -= 1
    return ""


def decides(line: str, name: str, constant: bool) -> set[str]:
    """How the line decides something by `name`: empty when it doesn't."""
    text = _STRING.sub('""', line)
    word = rf"(?:[\w$]+\.)*{_word(name)}"
    value = word if constant else word + r"(?:\([^()]*\))?"
    out = set()
    looped = re.search(rf"\bfor\b[^:]*\b(in|of)\s+{word}", text)
    op = r"(?:===?|!==?|<=|>=|(?<=\s)[<>](?=\s)|\bnot in\b|\bin\b|\bis\b(?:\s+not\b)?)"
    if not looped and re.search(rf"{op}\s*{value}|{value}\s*{op}", text):
        out.add(COMPARE)
    if any(re.search(word, c) for c in _conditions(text)):
        out.add(BRANCH)
    if constant:
        if re.search(rf"[\w)\]]\[\s*{word}\s*\]", text):
            out.add(LOOKUP)
        for m in re.finditer(_word(name), text):
            callee = _call(text, m.start())
            owner, _, short = callee.rpartition(".")
            if (_FINDS.search(short) and not _APP.search(owner)) or (
                _WRITES.search(short) and _STORES.search(owner)
            ):
                out.add(LOOKUP)
    return out


def shows(line: str, name: str) -> bool:
    """Whether a line only prints, formats or returns a changed constant."""
    text = _STRING.sub('""', line)
    word = _word(name)
    if not re.search(word, line):
        return False  # used under another name: it can't be told
    return bool(
        not re.search(word, text)
        or _PRINTS.search(text)
        or re.search(rf"\breturn\s+{word}\s*[;,]?\s*$", text)
        or re.search(rf'""\s*:\s*{word}', text)
    )


def equality(line: str, name: str) -> bool:
    """Compared for being the same, or looked up by: an old value no longer matches."""
    text = _STRING.sub('""', line)
    word = rf"(?:[\w$]+\.)*{_word(name)}"
    same = re.search(rf"[!=]==?\s*{word}|{word}\s*[!=]==?", text)
    return bool(same) or LOOKUP in decides(line, name, True)


def kept(*texts: str) -> bool:
    """Whether the place is about data that outlives a deploy."""
    return any(re.search(r"(?i)cache|(?<![a-z])stor(e|ed|age)(?![a-z])|session", t) for t in texts)
