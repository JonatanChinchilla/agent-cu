"""Query: the string a caller uses to name a window, and its resolution rules.

Precedence is fixed and ambiguity never auto-resolves — see ADR 0003.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .errors import AmbiguousQuery, WindowNotFound
from .model import Window

PREFIXES = ("address:", "class:", "title:")
_HEX_ADDRESS = re.compile(r"^0x[0-9a-f]+$", re.IGNORECASE)


@dataclass(frozen=True)
class Query:
    text: str

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.text

    def resolve(self, windows: Sequence[Window], *, active: Window | None = None) -> Window:
        """Return the one window this query names, or raise."""
        text = self.text.strip()
        if not text:
            raise WindowNotFound(self.text)

        if text == "active":
            if active is None:
                raise WindowNotFound("active (no window has focus)")
            return active

        for level in self._levels(text, windows):
            if level:
                if len(level) > 1:
                    raise AmbiguousQuery(self.text, list(level))
                return level[0]

        raise WindowNotFound(self.text)

    def _levels(self, text: str, windows: Sequence[Window]) -> Iterable[list[Window]]:
        """Yield candidate matches, most precise level first."""
        if text.startswith("address:") or _HEX_ADDRESS.match(text):
            wanted = text.removeprefix("address:").lower()
            yield [
                w
                for w in windows
                if w.address.lower() == wanted
                or w.address.lower().removeprefix("0x") == wanted.removeprefix("0x")
            ]
            return

        if text.startswith("class:"):
            yield self._regex(text[len("class:") :], windows, lambda w: w.class_)
            return

        if text.startswith("title:"):
            yield self._regex(text[len("title:") :], windows, lambda w: w.title)
            return

        needle = text.casefold()
        yield [w for w in windows if needle in w.title.casefold()]
        yield [w for w in windows if needle in w.class_.casefold()]

    @staticmethod
    def _regex(pattern: str, windows: Sequence[Window], field) -> list[Window]:
        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error:
            rx = re.compile(re.escape(pattern), re.IGNORECASE)
        return [w for w in windows if rx.search(field(w))]


def resolve(text: str, windows: Sequence[Window], *, active: Window | None = None) -> Window:
    """Convenience wrapper for callers that hold the text, not a Query."""
    return Query(text).resolve(windows, active=active)
