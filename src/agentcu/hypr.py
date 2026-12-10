"""The Hyprland adapter: window truth, focus, cursor position.

Focus goes through `hyprctl repl` because `hyprctl dispatch <verb> ...` is broken on this
Hyprland 0.57.2 build (`hl.dispatch(...)` is the Lua shorthand the error message points at).
Within the REPL, `hl.dsp.event("focuswindow address:...")` prints a Dispatcher but does NOT
move focus; `hl.dispatch(hl.dsp.focus({window = "address:..."}))` does. See ADR 0001.
"""

from __future__ import annotations

from collections.abc import Sequence

from .errors import MissingCapability
from .model import Monitor, Window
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

    # -- Monitors --------------------------------------------------------

    def monitors(self) -> Sequence[Monitor]:
        data = run_json([self.binary, "monitors", "-j"], capability="shot") or []
        return [Monitor.from_hypr(entry) for entry in data]

    def scale_for(self, window: Window | None = None) -> float:
        """The scale of the monitor showing `window`, else the focused monitor."""
        monitors = list(self.monitors())
        if not monitors:
            return 1.0
        if window is not None:
            for monitor in monitors:
                if monitor.id == window.monitor:
                    return monitor.scale
        for monitor in monitors:
            if monitor.focused:
                return monitor.scale
        return monitors[0].scale

    def desktop_geometry(self) -> tuple[int, int, int, int]:
        """The bounding box of every monitor, in logical coordinates."""
        monitors = list(self.monitors())
        if not monitors:
            raise MissingCapability("Hyprland reports no monitors", capability="shot")
        left = min(m.geometry.x for m in monitors)
        top = min(m.geometry.y for m in monitors)
        right = max(m.geometry.x + m.geometry.width for m in monitors)
        bottom = max(m.geometry.y + m.geometry.height for m in monitors)
        return (left, top, right - left, bottom - top)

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
