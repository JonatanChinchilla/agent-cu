"""The wtype adapter: a `Keyboard` into whatever window has focus.

`wtype` needs the target focused; callers use `focus` first. Multiline text is sent as
literal lines separated by `Return`, because `wtype` takes its text as one argument.
"""

from __future__ import annotations

from collections.abc import Sequence

from .errors import MissingCapability
from .proc import CommandError, have, run

# Friendlier aliases for the XKB key names wtype wants.
KEY_ALIASES = {
    "enter": "Return",
    "return": "Return",
    "esc": "Escape",
    "escape": "Escape",
    "tab": "Tab",
    "space": "space",
    "backspace": "BackSpace",
    "delete": "Delete",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "home": "Home",
    "end": "End",
    "pageup": "Prior",
    "pagedown": "Next",
    "ctrl+c": "c",
    "super": "Super_L",
}

MODIFIER_ALIASES = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "super": "logo",
    "meta": "logo",
    "cmd": "logo",
    "logo": "logo",
}


class Wtype:
    """A `Keyboard` over wtype."""

    def __init__(self, binary: str = "wtype") -> None:
        self.binary = binary

    def available(self) -> tuple[bool, str]:
        if not have(self.binary):
            return False, "wtype is not installed"
        return True, f"{self.binary} present (types into the focused window)"

    def type_text(self, text: str) -> None:
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        for index, line in enumerate(lines):
            if index:
                self.press("Return")
            if line:
                run([self.binary, "--", line], capability="keyboard")

    def press(self, key: str) -> None:
        name = KEY_ALIASES.get(key.lower(), key)
        run([self.binary, "-k", name], capability="keyboard")

    def chord(self, modifiers: Sequence[str], key: str) -> None:
        argv = [self.binary]
        for modifier in modifiers:
            argv += ["-M", MODIFIER_ALIASES.get(modifier.lower(), modifier)]
        argv += ["-k", KEY_ALIASES.get(key.lower(), key)]
        run(argv, capability="keyboard")

    def send_sequence(self, keys: Sequence[str]) -> None:
        """Press a list of named keys in order, one wtype call each."""
        for key in keys:
            self.press(key)

    @staticmethod
    def parse_key(token: str) -> tuple[tuple[str, ...], str]:
        """Split `ctrl+shift+Return` into its modifiers and its final key."""
        parts = [part for part in token.split("+") if part]
        if not parts:
            raise CommandError("empty key", capability="keyboard")
        if len(parts) == 1:
            return ((), parts[0])
        return (tuple(parts[:-1]), parts[-1])


__all__ = ["KEY_ALIASES", "MODIFIER_ALIASES", "MissingCapability", "Wtype"]
