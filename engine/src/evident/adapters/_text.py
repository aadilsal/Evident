"""Strings the source spells out indirectly: how adapters read a path or prefix argument."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

JSON = dict[str, Any]
# A path prefix and how sure we are of it. 1.0: a literal. DEFAULT: a settings default, which the
# environment can override. MAYBE: a constant some branch reassigns. 0.0: not resolvable.
Text = tuple[str, float]
DEFAULT_CONF = 0.9
MAYBE_CONF = 0.5
UNKNOWN: Text = ("", 0.0)
NONE: Text = ("", 1.0)
MAX_DEPTH = 12


def capped(got: Text | None, conf: float) -> Text | None:
    return (got[0], min(got[1], conf)) if got is not None else None


def composite(desc: JSON, part: Callable[[JSON], Text | None]) -> Text | None:
    """Literals, concatenations and `a or b`; `part` resolves the pieces."""
    k = desc.get("k")
    if k == "str":
        return (str(desc["value"]), 1.0)
    if k == "none":
        return NONE
    if k == "fstr":
        value, conf = "", 1.0
        for piece in desc["parts"]:
            got = part(piece)
            if got is None:
                return None
            value, conf = value + got[0], min(conf, got[1])
        return (value, conf)
    if k == "or":
        left = part(desc["parts"][0])
        return (
            left if left is not None and left[0] else capped(part(desc["parts"][1]), DEFAULT_CONF)
        )
    return None
