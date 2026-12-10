"""The Hyprland adapter: window truth, focus, cursor position.

Focus goes through `hyprctl repl` because `hyprctl dispatch <verb> ...` is broken on this
Hyprland 0.57.2 build (`hl.dispatch(...)` is the Lua shorthand the error message points at).
Within the REPL, `hl.dsp.event("focuswindow address:...")` prints a Dispatcher but does NOT
move focus; `hl.dispatch(hl.dsp.focus({window = "address:..."}))` does. See ADR 0001.
"""

from __future__ import annotations

from collections.abc import Sequence

from .errors import MissingCapability
from .model import Desktop, Monitor, Window
from .proc import CommandError, have, run_json, run_text


class Hyprland:
    """A `Windows` + `Monitors` + cursor-position adapter over the `hyprctl` socket."""

    def __init__(self, binary: str = "hyprctl") -> None:
        self.binary = binary

    # -- Windows ---------------------------------------------------------

    def clients(self) -> Sequence[Window]:
        data = run_json([self.binary, "clients", "-j"], capability="windows") or []
        windows = [Window.from_hypr(entry) for entry in data]
        return [w for w in windows if w.mapped]

    def active(self) -> Window | None:
        data = run_json([self.binary, "activewindow", "-j"], capability="windows") or {}
        if not isinstance(data, dict) or not data.get("address"):
            return None
        return Window.from_hypr(data)

    def focus(self, window: Window) -> None:
        """Focus by address through the Lua REPL, the path that works on 0.57.2."""
        script = f'hl.dispatch(hl.dsp.focus({{window = "address:{window.address}"}}))'
        run_text([self.binary, "repl"], input_bytes=script.encode(), capability="focus")

    def move_window(self, window: Window, x: int, y: int) -> None:
        """Move a window's top-left to a layout coordinate, through the same Lua REPL.

        Used by tests and by agents that need a window out of the way; `hl.dsp.window.move`
        is a table in the Lua API, so the call is `hl.dispatch(hl.dsp.window.move({...}))`.
        """
        script = (
            "hl.dispatch(hl.dsp.window.move({window = "
            f'"address:{window.address}", x = {int(x)}, y = {int(y)}}}))'
        )
        run_text([self.binary, "repl"], input_bytes=script.encode(), capability="windows")

    def devices(self) -> list[dict]:
        """The input devices the compositor knows, for leak checks."""
        data = run_json([self.binary, "devices", "-j"], capability="pointer") or {}
        if not isinstance(data, dict):
            return []
        out: list[dict] = []
        for group in ("mice", "keyboards", "tablets", "touch"):
            entries = data.get(group) or []
            if isinstance(entries, list):
                out.extend(e for e in entries if isinstance(e, dict))
        return out

    # -- Monitors --------------------------------------------------------

    def monitors(self) -> Sequence[Monitor]:
        data = run_json([self.binary, "monitors", "-j"], capability="shot") or []
        return [Monitor.from_hypr(entry) for entry in data]

    def desktop(self) -> Desktop:
        """The monitor layout as one value: scale and region come from here."""
        return Desktop(tuple(self.monitors()))

    def scale_for(self, window: Window | None = None) -> float:
        """The scale of the monitor showing `window`, else the focused monitor."""
        return self.desktop().scale_for(window)

    def desktop_geometry(self) -> tuple[int, int, int, int]:
        """The bounding box of every monitor, in logical coordinates."""
        box = self.desktop().bounding_box()
        return (box.x, box.y, box.width, box.height)

    # -- Cursor ----------------------------------------------------------

    def cursor(self) -> tuple[int, int]:
        raw = run_text([self.binary, "cursorpos"], capability="pointer").strip()
        try:
            x, y = (int(float(v)) for v in raw.replace(",", " ").split())
        except ValueError as exc:
            raise CommandError(
                f"hyprctl cursorpos returned {raw!r}", capability="pointer"
            ) from exc
        return (x, y)

    # -- Capability probe -------------------------------------------------

    def available(self) -> tuple[bool, str]:
        if not have(self.binary):
            return False, "hyprctl is not installed"
        try:
            clients = run_json([self.binary, "clients", "-j"], capability="windows")
            monitors = run_json([self.binary, "monitors", "-j"], capability="shot")
        except CommandError as exc:
            return False, str(exc)
        return True, (
            f"hyprctl answers; {len(clients or [])} clients, {len(monitors or [])} monitor(s)"
        )
