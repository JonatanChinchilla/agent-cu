"""Session: the one object a caller holds, composing every adapter behind one verb set."""

from __future__ import annotations

import contextlib
import json
import threading
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from .errors import MissingCapability, PointerBusy, StaleTarget, UsageError
from .locking import PointerLease, default_lock_path, pointer_lock
from .model import Element, Geometry, Monitor, ResolvedPoint, Shot, Window
from .pointer import Pointer
from .query import Query

#: Placeholder for a point whose monitor the fake layout did not know.
_UNKNOWN_MONITOR = Monitor(name="unknown", id=-1, geometry=Geometry(0, 0, 0, 0), scale=1.0)


class Session:
    """The driver. Holds adapters; never decides *what* to click, only executes."""

    #: The pointer is a machine-wide resource with one relative-motion device, so its
    #: critical section is protected twice: an in-process RLock (threads sharing this
    #: Session) inside a cross-process `flock` (separate `cu` processes). A thread lock
    #: alone cannot serialise processes, and a rival closed loop reads `cursorpos` as its
    #: own feedback — it looks exactly like a stuck cursor. See ADR 0002.
    _POINTER_LOCK = threading.RLock()

    def __init__(
        self,
        *,
        hypr,
        screen,
        keyboard,
        tree,
        reader,
        cursor=None,
        scratch: Path | None = None,
        pointer: Pointer | None = None,
        pointer_timeout: float = 30.0,
        pointer_lock_path: Path | None = None,
    ) -> None:
        self.hypr = hypr
        self.screen = screen
        self.keyboard = keyboard
        self.tree = tree
        self.reader = reader
        self._cursor = cursor
        self._pointer = pointer
        self.scratch = Path(scratch) if scratch else Path("/tmp/agent-cu")
        # The pointer lock is machine-wide on purpose: `scratch` varies per call, and two
        # processes coordinating through different files would not be coordinating at all.
        self.pointer_timeout = float(pointer_timeout)
        self.pointer_lock_path = (
            Path(pointer_lock_path) if pointer_lock_path is not None else default_lock_path()
        )

    # -- construction -----------------------------------------------------

    @classmethod
    def local(cls, **overrides: Any) -> "Session":
        """A Session over this machine's real backends."""
        from .hypr import Hyprland
        from .keyboard import Wtype
        from .ocr import Tesseract
        from .shot import Grim
        from .tree import AtspiTree

        hypr = overrides.pop("hypr", None) or Hyprland()
        return cls(
            hypr=hypr,
            screen=overrides.pop("screen", None) or Grim(),
            keyboard=overrides.pop("keyboard", None) or Wtype(),
            tree=overrides.pop("tree", None) or AtspiTree(),
            reader=overrides.pop("reader", None) or Tesseract(),
            **overrides,
        )

    # -- windows ----------------------------------------------------------

    def windows(self) -> list[Window]:
        return list(self.hypr.clients())

    def active(self) -> Window | None:
        return self.hypr.active()

    def find(self, query: str) -> Window:
        """Resolve a query against the live window list."""
        return Query(query).resolve(self.windows(), active=self.active())

    def focus(self, query: str) -> Window:
        window = self.find(query)
        self.hypr.focus(window)
        return window

    # -- screenshots ------------------------------------------------------

    def shot(
        self,
        *,
        window: str | None = None,
        geometry: str | None = None,
        geometry_obj: Geometry | None = None,
        out: Path | None = None,
        scale: float | None = None,
        sidecar: bool = True,
    ) -> Shot:
        """Capture the whole desktop, one window, or an explicit rectangle.

        `sidecar` writes `<png>.json` beside the image with the geometry, scale and window
        it was taken for, so a later `cu click --pixel` can re-resolve the point against
        the live layout and refuse a stale one (ADR 0009).
        """
        target: Window | None = None
        region: Geometry | None = geometry_obj

        if window is not None:
            target = self.find(window)
            region = target.geometry
        elif geometry is not None:
            try:
                region = Geometry.parse(geometry)
            except ValueError as exc:
                raise UsageError(str(exc)) from exc
        elif region is None:
            region = Geometry(*self.hypr.desktop_geometry())

        if target is None and (region.width <= 0 or region.height <= 0):
            # A named window gets the more useful message from `_capture`, which can name
            # the window and say whether it is minimised or simply off every output.
            raise UsageError(f"refusing to capture an empty region: {region.as_grim()}")

        return self._capture(target, region, out, scale, sidecar=sidecar)

    def _capture(
        self,
        target: Window | None,
        region: Geometry,
        out: Path | None,
        scale: float | None,
        *,
        sidecar: bool = True,
    ) -> Shot:
        """Capture `region` (belonging to `target` when one was named) and describe it.

        A window is clamped to the monitor that shows it before `grim` sees it: a window
        that is partly off-screen, or whose geometry Hyprland reports past the output,
        otherwise makes grim fail with "supplied geometry did not intersect with any
        outputs" and no PNG. A window with no area left is a clear error, not a crash and
        not an empty image reported as success.
        """
        desktop = self.hypr.desktop()
        monitor_region = desktop.region_for(target)
        if target is not None:
            reason = target.degenerate_reason()
            if reason is not None:
                raise UsageError(reason)
            if monitor_region is not None:
                clamped = region.clamp(monitor_region)
                if clamped.width <= 0 or clamped.height <= 0:
                    raise UsageError(
                        f"{target.class_} (address:{target.address}) is at {region.as_grim()}, "
                        f"outside every output — nothing to capture"
                    )
                region = clamped
        effective_scale = float(scale) if scale is not None else desktop.scale_for(target)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        suffix = "desktop" if target is None else _slug(target.class_ or target.title)
        path = Path(out) if out else self.scratch / f"{stamp}-{suffix}.png"
        pixels = self.screen.capture(region, path, effective_scale)
        shot = Shot(
            path=path,
            geometry=region,
            scale=effective_scale,
            pixels=pixels,
            window=target.address if target else None,
        )
        if sidecar:
            _write_sidecar(shot)
        return shot

    # -- pointer ----------------------------------------------------------

    def _pointer_for(self) -> Pointer:
        if self._pointer is None:
            if self._cursor is None:
                from .uinput import UInputCursor

                self._cursor = UInputCursor(self.hypr)
            self._pointer = Pointer(self._cursor)
        # `_cursor.open()` is idempotent in both backends and must run per call: a call
        # that just closed the device (see `close_pointer`) needs it opened again.
        self._cursor.open()
        return self._pointer

    def click(
        self,
        query: str,
        *,
        element: str | None = None,
        at: tuple[float, float] | None = None,
        button: str = "left",
        focus_first: bool = True,
        relative: bool = True,
        action: str | None = None,
    ) -> dict[str, Any]:
        """Click an element's action, a point inside the window, or its centre."""
        window = self.find(query)

        if element is not None:
            self.tree.invoke(window, element, action)
            return {
                "window": window.address,
                "class": window.class_,
                "mode": "element",
                "element": element,
                "action": action or "activate",
            }

        if at is not None:
            x, y = window.geometry.relative(*at) if relative else (float(at[0]), float(at[1]))
        else:
            x, y = window.geometry.center

        if not window.geometry.contains(*((x, y))):
            if relative:
                raise UsageError(
                    f"point {x},{y} is outside {window.class_} at {window.geometry.as_grim()}"
                )

        if focus_first:
            self.hypr.focus(window)

        self._check_reachable(x, y)
        with self._pointer_section():
            pointer = self._pointer_for()
            try:
                landed = pointer.click_at(x, y, button)
            finally:
                self.close_pointer()
        return {
            "window": window.address,
            "class": window.class_,
            "mode": "point",
            "at": [x, y],
            "landed": list(landed),
            "button": button,
            "relative": relative,
        }

    def click_point(self, x: float, y: float, button: str = "left") -> tuple[int, int]:
        """Click a desktop point that belongs to no window (the desktop itself).

        The window-address path focuses a window first; a point resolved against the whole
        desktop has none to focus, so it goes straight to the closed loop.
        """
        self._check_reachable(x, y)
        with self._pointer_section():
            try:
                return self._pointer_for().click_at(x, y, button)
            finally:
                self.close_pointer()

    def move(self, x: float, y: float) -> tuple[int, int]:
        self._check_reachable(x, y)
        with self._pointer_section():
            try:
                return self._pointer_for().move_to(x, y)
            finally:
                self.close_pointer()

    @contextlib.contextmanager
    def _pointer_section(self) -> Iterator[PointerLease]:
        """Serialise one pointer call against threads here and other `cu` processes.

        The thread lock makes same-Session reentrancy safe; the `flock` is what actually
        coordinates processes. A lease that could not be taken raises `PointerBusy`
        instead of running anyway (ADR 0002): two concurrent closed loops each read the
        other's cursor motion as a stuck cursor, so "busy" is the honest answer.
        """
        with Session._POINTER_LOCK:
            with pointer_lock(self.pointer_lock_path, self.pointer_timeout) as lease:
                if not lease.held:
                    raise PointerBusy(lease.holder, self.pointer_timeout)
                yield lease

    def _check_reachable(self, x: float, y: float) -> None:
        """Reject a target no amount of stepping can reach, before burning the budget.

        The test is per output, not the bounding box: L-shaped and stacked layouts leave
        dead space inside their bounding box where there is no pixel to land on, so a
        bounding-box check would accept the point and the loop would spend its whole
        budget before reporting a stuck cursor (ADR 0007). Fail at once and say where the
        outputs actually are.
        """
        desktop = self.hypr.desktop()
        if desktop.on_an_output(x, y):
            return
        box = desktop.bounding_box()
        rectangles = ", ".join(m.geometry.as_grim() for m in desktop.monitors)
        where = "the desktop" if box.contains(x, y) else "every output"
        raise UsageError(
            f"{x:g},{y:g} is outside {where} ({rectangles}); the pointer cannot reach it"
        )

    def resolve_point(
        self,
        *,
        shot: Path | None = None,
        window: str | None = None,
        pixel: tuple[float, float] | None = None,
        point: tuple[float, float] | None = None,
        at: tuple[float, float] | None = None,
        scale: float | None = None,
    ) -> ResolvedPoint:
        """Turn a pixel, a desktop point or a window-relative point into a live point.

        A point is only useful if it still means the same thing: between the shot an agent
        looked at and the click it makes, the window may have moved, the monitor may have
        changed scale, or the desktop may have been rearranged. `StaleTarget` makes that a
        named failure with the numbers, instead of a click 400 px away from the target.
        """
        if sum(option is not None for option in (pixel, point, at)) != 1:
            raise UsageError("say where the point is: exactly one of --pixel, --point, --at")

        target: Window | None = None
        if window is not None:
            target = self.find(window)
        elif at is not None:
            active = self.active()
            if active is None:
                raise MissingCapability("no window is focused and none was named", capability="windows")
            target = active

        if pixel is not None or shot is not None:
            if shot is None or pixel is None:
                raise UsageError("a screenshot pixel needs both --shot and --pixel")
            if at is not None or point is not None:
                raise UsageError("--pixel cannot be combined with --point or --at")
            current = self.find(f"address:{target.address}") if target is not None else None
            geometry = current.geometry if current is not None else self.hypr.desktop().bounding_box()
            origin = shot_origin(shot, self.hypr)
            effective = float(scale) if scale is not None else self.hypr.desktop().scale_for(current)
            x = origin.x + pixel[0] / effective
            y = origin.y + pixel[1] / effective
            monitor = self.hypr.desktop().monitor_at(x, y)
            if monitor is None:
                raise StaleTarget(
                    f"pixel {pixel[0]:g},{pixel[1]:g} of {shot.name} maps to {x:.0f},{y:.0f}, "
                    "which is on no output now — the layout changed since that shot"
                )
            if current is not None:
                if origin != current.geometry:
                    raise StaleTarget(
                        f"{shot.name} was captured for {current.class_} at {origin.as_grim()}, "
                        f"but it is now at {current.geometry.as_grim()}; take a fresh `cu shot`"
                    )
                if not current.geometry.contains(x, y):
                    raise StaleTarget(
                        f"pixel {pixel[0]:g},{pixel[1]:g} of {shot.name} maps to {x:.0f},{y:.0f}, "
                        f"outside {current.class_} at {current.geometry.as_grim()}"
                    )
            return ResolvedPoint(
                x=round(x), y=round(y),
                window=current.address if current is not None else "desktop",
                monitor=monitor.name, geometry=geometry, source="pixels",
            )

        if at is not None:
            assert target is not None  # noqa: S101 - branch guarantees it
            x, y = target.geometry.relative(*at)
            if not target.geometry.contains(x, y):
                raise UsageError(
                    f"point {at[0]:g},{at[1]:g} is outside {target.class_} at "
                    f"{target.geometry.as_grim()}"
                )
            return ResolvedPoint(
                x=round(x), y=round(y), window=target.address,
                monitor=(self.hypr.desktop().monitor_at(x, y) or _UNKNOWN_MONITOR).name,
                geometry=target.geometry, source="window-relative",
            )

        assert point is not None  # noqa: S101 - branch guarantees it
        x, y = float(point[0]), float(point[1])
        if target is not None:
            if not target.geometry.contains(x, y):
                raise StaleTarget(
                    f"{x:g},{y:g} is outside {target.class_} at {target.geometry.as_grim()}; "
                    "the window moved since that point was chosen"
                )
        return ResolvedPoint(
            x=round(x), y=round(y),
            window=target.address if target is not None else "desktop",
            monitor=(self.hypr.desktop().monitor_at(x, y) or _UNKNOWN_MONITOR).name,
            geometry=target.geometry if target is not None else self.hypr.desktop().bounding_box(),
            source="point",
        )

    def close_pointer(self) -> None:
        """Tear the cursor device down; the next call opens a fresh one.

        The uinput device is opened per pointer call and closed here even on failure, so
        repeated calls do not accumulate devices in the compositor (issue #4, ADR 0002).
        """
        cursor = self._cursor
        close = getattr(cursor, "close", None)
        if cursor is not None and callable(close):
            close()

    def cursor_position(self) -> tuple[int, int]:
        return self.hypr.cursor()

    # -- keyboard ---------------------------------------------------------

    def type_text(
        self, text: str, *, window: str | None = None, submit: bool = False,
        submit_key: str = "Return",
    ) -> dict[str, Any]:
        """Type `text`, optionally pressing the submit key in the same process.

        Story 15: type then submit in one call, so a compositor focus change between two
        process launches cannot send the submit key to the wrong window.
        """
        if window is not None:
            self.focus(window)
        self.keyboard.type_text(text)
        sent: list[str] = []
        if submit:
            self.key([submit_key])
            sent.append(submit_key)
        return {"typed": len(text), "window": window, "keys": sent}

    def key(self, tokens: Sequence[str], *, window: str | None = None) -> dict[str, Any]:
        from .keyboard import Wtype

        if window is not None:
            self.focus(window)
        sent = []
        for token in tokens:
            modifiers, base = Wtype.parse_key(token)
            self.keyboard.chord(modifiers, base) if modifiers else self.keyboard.press(base)
            sent.append(token)
        return {"keys": sent, "window": window}

    # -- tree -------------------------------------------------------------

    def tree_of(self, query: str, *, depth: int = 6) -> tuple[Window, list[Element]]:
        window = self.find(query)
        return window, list(self.tree.elements(window, depth))

    def set_element_text(self, query: str, path: str, text: str) -> dict[str, Any]:
        window = self.find(query)
        self.tree.set_text(window, path, text)
        return {"window": window.address, "element": path, "text": text}

    # -- read -------------------------------------------------------------

    def read(
        self,
        *,
        window: str | None = None,
        with_boxes: bool = False,
        upscale: float | None = None,
    ) -> dict[str, Any]:
        """OCR a shot of one window (or the focused one) into text.

        `upscale` captures above the monitor's native density (`grim -s`), which is what
        saves small text on a scale-1.0 panel: at 1:1 an 11 pt label came back with the
        wrong case and lost parentheses. Pass a factor, or `up:` keys in the JSON result
        make the factor visible so boxes can be mapped back.
        """
        if window is None:
            active = self.active()
            if active is None:
                raise MissingCapability(
                    "no window is focused and none was named", capability="windows"
                )
            target = active
        else:
            target = self.find(window)
        scale = None
        if upscale is not None and upscale > 0:
            scale = self.hypr.desktop().scale_for(target) * float(upscale)
        shot = self._capture(target, target.geometry, None, scale)
        text = self.reader.text(shot.path)
        result: dict[str, Any] = {
            "window": target.address,
            "shot": shot.to_dict(),
            "text": text,
        }
        if with_boxes:
            result["words"] = self.reader.words(shot.path)
        if scale is not None:
            result["upscale"] = scale / self.hypr.desktop().scale_for(target)
        return result


def _write_sidecar(shot: Shot) -> None:
    """Record what the image was taken for, next to it, so a later click can check it."""
    sidecar = shot.path.with_suffix(shot.path.suffix + ".json")
    payload = {
        "path": str(shot.path),
        "geometry": shot.geometry.to_dict(),
        "scale": shot.scale,
        "pixels": {"width": shot.pixels[0], "height": shot.pixels[1]},
        "window": shot.window,
    }
    try:
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError:  # pragma: no cover - a read-only scratch dir must not fail a shot
        pass


def shot_origin(shot: Path, hypr) -> Geometry:
    """The rectangle `shot` was captured for, from `<png>.json` written beside it.

    A PNG carries no origin, and an agent that passes a path from an earlier call needs
    the geometry that accompanied it. `cu shot --json` writes the sidecar; when it is
    missing, the rectangle is inferred from the PNG and the window it names, which is
    close enough to detect a moved window but not to invent one.
    """
    sidecar = shot.with_suffix(shot.suffix + ".json")
    if sidecar.exists():
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
            return Geometry.parse(
                f"{payload['geometry']['x']},{payload['geometry']['y']} "
                f"{payload['geometry']['width']}x{payload['geometry']['height']}"
            )
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            pass
    raise UsageError(
        f"no geometry recorded beside {shot.name}; pass --scale and re-take the shot "
        "with `cu shot --json`, or resolve with --at/--point instead"
    )


def _slug(text: str, limit: int = 32) -> str:
    keep = [ch.lower() if ch.isalnum() else "-" for ch in text.strip()]
    slug = "".join(keep).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return (slug or "window")[:limit]
