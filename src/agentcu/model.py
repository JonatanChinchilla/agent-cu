"""Domain values: rectangles, windows, monitors, shots, elements, doctor rows."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Geometry:
    """A rectangle in Hyprland logical layout coordinates: `x,y wxh`."""

    x: int
    y: int
    width: int
    height: int

    @classmethod
    def from_pair(cls, at: list[int] | tuple[int, int], size: list[int] | tuple[int, int]) -> "Geometry":
        return cls(int(at[0]), int(at[1]), int(size[0]), int(size[1]))

    @classmethod
    def parse(cls, text: str) -> "Geometry":
        """Parse `x,y wxh`, the syntax `grim -g` and Hyprland use."""
        try:
            where, wh = text.split()
            x, y = (int(v) for v in where.split(","))
            w, h = (int(v) for v in wh.lower().split("x"))
        except ValueError as exc:  # noqa: PERF203 - one message for every shape
            raise ValueError(
                f"geometry must look like 'x,y wxh' (e.g. '312,287 1296x958'), got {text!r}"
            ) from exc
        return cls(x, y, abs(w), abs(h))

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def contains(self, x: float, y: float) -> bool:
        """Half-open membership: the right and bottom edges are outside.

        A point at `x+width` is the first pixel of the *next* position; including it made
        `Desktop.monitor_at()` accept a point that `Desktop.holes()` also reported as a
        hole (Codex third pass). The renderer's last visible pixel is `x+width-1`.
        """
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height

    def relative(self, x: float, y: float) -> tuple[int, int]:
        """Map a point inside this rectangle to absolute desktop coordinates."""
        return (round(self.x + x), round(self.y + y))

    def clamp(self, outer: "Geometry") -> "Geometry":
        """This rectangle intersected with `outer`; a zero size when they do not meet.

        Used to keep a capture inside the monitor that shows the window, so `grim` never
        receives a rectangle that extends past every output.
        """
        left = max(self.x, outer.x)
        top = max(self.y, outer.y)
        right = min(self.x + self.width, outer.x + outer.width)
        bottom = min(self.y + self.height, outer.y + outer.height)
        return Geometry(left, top, max(0, right - left), max(0, bottom - top))

    def as_grim(self) -> str:
        return f"{self.x},{self.y} {self.width}x{self.height}"

    def to_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


def logical_size(physical_width: int, physical_height: int, scale: float, transform: int = 0) -> tuple[int, int]:
    """Physical pixels to the logical size Hyprland lays out, honouring rotation.

    `hyprctl monitors -j` reports `width`/`height` in DEVICE pixels and `scale`, while
    every other coordinate the driver touches (window `at`/`size`, `cursorpos`, the
    workspace layout, `grim -g`) is in LOGICAL pixels. Hyprland divides the *transformed*
    size by the scale (`src/output/Monitor.cpp`):

        xfmd  = m_transform % 2 == 1 ? {pixelSize.y, pixelSize.x} : pixelSize
        m_size = (xfmd / m_scale).round()

    so a 90/270-degree rotation swaps width and height. Ignoring `transform` gave a turned
    panel the landscape size of its own portrait: a 3840x2160 monitor at transform 1 and
    scale 1.6 is 1350x2400 logical, not 2400x1350, and every capture and click on it would
    be wrong. See ADR 0006.
    """
    width, height = physical_width, physical_height
    if int(transform) % 2 == 1:
        width, height = height, width
    if not scale or scale <= 0:
        return (width, height)
    return (round(width / scale), round(height / scale))


@dataclass(frozen=True)
class Monitor:
    name: str
    id: int
    geometry: Geometry
    scale: float
    focused: bool = False
    #: 0..7, Hyprland's `transform`; odd values are the 90/270-degree rotations.
    transform: int = 0

    @classmethod
    def from_hypr(cls, data: dict[str, Any]) -> "Monitor":
        scale = float(data.get("scale", 1.0) or 1.0)
        transform = int(data.get("transform", 0) or 0)
        width, height = logical_size(
            int(data.get("width", 0)), int(data.get("height", 0)), scale, transform
        )
        return cls(
            name=str(data.get("name", "")),
            id=int(data.get("id", 0)),
            geometry=Geometry(int(data.get("x", 0)), int(data.get("y", 0)), width, height),
            scale=scale,
            focused=bool(data.get("focused", False)),
            transform=transform,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "id": self.id,
            "geometry": self.geometry.to_dict(),
            "scale": self.scale,
            "transform": self.transform,
            "focused": self.focused,
        }


@dataclass(frozen=True)
class Window:
    """One mapped toplevel. Identity is the Hyprland `address`."""

    address: str
    class_: str
    title: str
    pid: int
    geometry: Geometry
    workspace: int
    monitor: int
    xwayland: bool = False
    mapped: bool = True
    focus_history: int = -1

    @classmethod
    def from_hypr(cls, data: dict[str, Any]) -> "Window":
        ws = data.get("workspace") or {}
        return cls(
            address=str(data.get("address", "")),
            class_=str(data.get("class", "") or data.get("initialClass", "")),
            title=str(data.get("title", "")),
            pid=int(data.get("pid", 0) or 0),
            geometry=Geometry.from_pair(
                data.get("at", [0, 0]), data.get("size", [0, 0])
            ),
            workspace=int(ws.get("id", 0) or 0),
            monitor=int(data.get("monitor", -1)),
            xwayland=bool(data.get("xwayland", False)),
            mapped=bool(data.get("mapped", True)),
            focus_history=int(data.get("focusHistoryID", -1)),
        )

    @property
    def label(self) -> str:
        return f"{self.class_} — {self.title}"

    def degenerate_reason(self) -> str | None:
        """Why this window cannot be captured, or None when it can be.

        A minimised window (or one that has not been laid out yet) is reported by
        Hyprland with a zero or near-zero size. `grim` cannot render it, so every caller
        that captures a window checks this first and gets a message naming the window and
        its geometry instead of an empty image reported as success.
        """
        if self.geometry.width <= 0 or self.geometry.height <= 0:
            return (
                f"{self.class_} (address:{self.address}) has no area to capture "
                f"({self.geometry.as_grim()}) — it is probably minimised or not laid out"
            )
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "class": self.class_,
            "title": self.title,
            "pid": self.pid,
            "geometry": self.geometry.to_dict(),
            "at": [self.geometry.x, self.geometry.y],
            "size": [self.geometry.width, self.geometry.height],
            "workspace": self.workspace,
            "monitor": self.monitor,
            "xwayland": self.xwayland,
            "mapped": self.mapped,
        }


@dataclass(frozen=True)
class ResolvedPoint:
    """A desktop point an agent derived from a Shot, checked against the layout now.

    `cu shot` hands back pixel coordinates; `Shot.to_desktop` maps them, but between the
    capture and the click the window may have moved, the monitor may have changed scale,
    or the desktop may have been rearranged. Re-resolving the point against the *current*
    window and monitor turns that silence into a named failure ("stale").
    """

    x: int
    y: int
    window: str
    monitor: str
    geometry: Geometry
    #: pixels, logical points, or a window-relative point (`at`)
    source: str = "pixels"

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": self.x,
            "y": self.y,
            "window": self.window,
            "monitor": self.monitor,
            "geometry": self.geometry.to_dict(),
            "source": self.source,
        }


@dataclass(frozen=True)
class Shot:
    """One PNG from `grim`, with the scale needed to go back to layout space."""

    path: Path
    geometry: Geometry
    scale: float
    pixels: tuple[int, int]
    window: str | None = None
    #: Original window rectangle before a clamp; equals `geometry` for a desktop shot.
    source_geometry: Geometry | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "geometry": self.geometry.to_dict(),
            "scale": self.scale,
            "pixels": {"width": self.pixels[0], "height": self.pixels[1]},
            "window": self.window,
            "source_geometry": (
                self.source_geometry.to_dict() if self.source_geometry is not None else None
            ),
        }

    def to_desktop(self, px: float, py: float) -> tuple[int, int]:
        """Map a pixel coordinate of this shot back to layout coordinates."""
        return (round(self.geometry.x + px / self.scale), round(self.geometry.y + py / self.scale))

    def to_pixels(self, x: float, y: float) -> tuple[int, int]:
        """The inverse of `to_desktop`: where a layout point lands in the PNG."""
        return (
            round((x - self.geometry.x) * self.scale),
            round((y - self.geometry.y) * self.scale),
        )


@dataclass(frozen=True)
class Desktop:
    """The monitor layout: the authority on logical coordinates and on scale.

    A capture's scale is the scale of the monitor that shows its window, so this is what
    `shot` and `read` consult instead of guessing. See ADR 0005.
    """

    monitors: tuple[Monitor, ...] = ()

    @classmethod
    def from_hypr(cls, data: Any) -> "Desktop":
        return cls(tuple(Monitor.from_hypr(entry) for entry in (data or [])))

    def focused(self) -> Monitor | None:
        for monitor in self.monitors:
            if monitor.focused:
                return monitor
        return self.monitors[0] if self.monitors else None

    def owner(self, window: Window | None) -> Monitor | None:
        """The monitor showing `window`, else the focused one."""
        if window is not None:
            for monitor in self.monitors:
                if monitor.id == window.monitor:
                    return monitor
        return self.focused()

    def scale_for(self, window: Window | None = None) -> float:
        monitor = self.owner(window)
        return monitor.scale if monitor is not None else 1.0

    def monitor_at(self, x: float, y: float) -> "Monitor | None":
        """The output actually under a layout point, or None for a hole in the layout."""
        for monitor in self.monitors:
            if monitor.geometry.contains(x, y):
                return monitor
        return None

    def on_an_output(self, x: float, y: float) -> bool:
        """Is this point on a real output — not merely inside the bounding box?

        L-shaped and stacked layouts leave dead space inside their bounding box (a laptop
        under a tall external, two offset outputs). A point there is on no output at all,
        so no amount of pointer travel reaches it: the closed loop would burn its whole
        budget and then report a stuck cursor, blaming a window that grabs nothing. This
        is the test the pointer uses instead, see ADR 0007.
        """
        return self.monitor_at(x, y) is not None

    def holes(self) -> "list[Geometry]":
        """The parts of the bounding box that are not covered by any output."""
        box = self.bounding_box()
        covered = [m.geometry for m in self.monitors]
        holes: list[Geometry] = []
        # Subtracting a union of rectangles is easiest in strips: walk the rows where the
        # set of covering outputs changes and report the gaps in each strip.
        edges = sorted({box.y, box.y + box.height} | {
            max(box.y, min(box.y + box.height, r.y))
            for r in covered
        } | {
            max(box.y, min(box.y + box.height, r.y + r.height))
            for r in covered
        })
        for top, bottom in zip(edges, edges[1:]):
            if bottom <= top:
                continue
            spans = sorted(
                (max(box.x, r.x), min(box.x + box.width, r.x + r.width))
                for r in covered
                if r.y <= top and r.y + r.height >= bottom
            )
            cursor = box.x
            for left, right in spans:
                if right <= left:
                    continue
                if left > cursor:
                    holes.append(Geometry(cursor, top, left - cursor, bottom - top))
                cursor = max(cursor, right)
            if cursor < box.x + box.width:
                holes.append(Geometry(cursor, top, box.x + box.width - cursor, bottom - top))
        return holes

    def region_for(self, window: Window | None) -> Geometry | None:
        """The rectangle of the monitor showing `window`, or None when unknown."""
        monitor = self.owner(window)
        return monitor.geometry if monitor is not None else None

    def bounding_box(self) -> Geometry:
        """The bounding box of every monitor, in logical coordinates."""
        from .errors import MissingCapability

        if not self.monitors:
            raise MissingCapability("Hyprland reports no monitors", capability="shot")
        left = min(m.geometry.x for m in self.monitors)
        top = min(m.geometry.y for m in self.monitors)
        right = max(m.geometry.x + m.geometry.width for m in self.monitors)
        bottom = max(m.geometry.y + m.geometry.height for m in self.monitors)
        return Geometry(left, top, right - left, bottom - top)

    def to_dict(self) -> dict[str, Any]:
        return {"monitors": [m.to_dict() for m in self.monitors]}


@dataclass(frozen=True)
class Element:
    """One node of the AT-SPI tree, addressed by its index path from the app root."""

    path: str
    role: str
    name: str
    actions: tuple[str, ...] = ()
    editable: bool = False
    geometry: Geometry | None = None
    children: int = 0

    @property
    def actionable(self) -> bool:
        return bool(self.actions)

    def to_dict(self) -> dict[str, Any]:
        geometry = self.geometry
        return {
            "path": self.path,
            "role": self.role,
            "name": self.name,
            "actions": list(self.actions),
            "editable": self.editable,
            "geometry": geometry.to_dict() if geometry else None,
            "geometry_trusted": bool(
                geometry and (geometry.width or geometry.height)
            ),
            "children": self.children,
        }


@dataclass
class Doctor:
    """The health report: one row per capability, with the evidence that decided it."""

    rows: list[dict[str, str]] = field(default_factory=list)

    OK = "ok"
    DEGRADED = "degraded"
    MISSING = "missing"

    def add(
        self,
        capability: str,
        state: str,
        evidence: str,
        fix: str = "",
        **details: Any,
    ) -> None:
        row = {"capability": capability, "state": state, "evidence": evidence, "fix": fix}
        row.update(details)
        self.rows.append(row)

    @property
    def healthy(self) -> bool:
        return all(row["state"] != self.MISSING for row in self.rows)

    def to_dict(self) -> dict[str, Any]:
        return {"healthy": self.healthy, "capabilities": self.rows}

    def to_text(self) -> str:
        lines = []
        marks = {self.OK: "ok  ", self.DEGRADED: "deg ", self.MISSING: "MISS"}
        for row in self.rows:
            line = f"{marks.get(row['state'], '?   ')} {row['capability']:<13} {row['evidence']}"
            if row["state"] != self.OK and row["fix"]:
                line += f"\n      fix: {row['fix']}"
            lines.append(line)
        return "\n".join(lines)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)
