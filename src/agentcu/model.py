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
        return self.x <= x <= self.x + self.width and self.y <= y <= self.y + self.height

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


@dataclass(frozen=True)
class Monitor:
    name: str
    id: int
    geometry: Geometry
    scale: float
    focused: bool = False

    @classmethod
    def from_hypr(cls, data: dict[str, Any]) -> "Monitor":
        # `hyprctl monitors -j` reports `width`/`height` in DEVICE pixels; every other
        # coordinate the driver touches (window `at`/`size`, `cursorpos`, workspace layout)
        # is in LOGICAL layout pixels. The logical size is the physical size divided by the
        # scale, which is what `grim -g` and the pointer loop both expect. Verified live on
        # this machine: DP-1 is 3840x2160 physical at scale 1.6, and the pointer clamps at
        # 2399x1350 — the logical desktop really is 2400x1350. See ADR 0006.
        scale = float(data.get("scale", 1.0) or 1.0)
        physical_width = int(data.get("width", 0))
        physical_height = int(data.get("height", 0))
        return cls(
            name=str(data.get("name", "")),
            id=int(data.get("id", 0)),
            geometry=Geometry(
                int(data.get("x", 0)),
                int(data.get("y", 0)),
                round(physical_width / scale) if scale else physical_width,
                round(physical_height / scale) if scale else physical_height,
            ),
            scale=scale,
            focused=bool(data.get("focused", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "id": self.id,
            "geometry": self.geometry.to_dict(),
            "scale": self.scale,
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
class Shot:
    """One PNG from `grim`, with the scale needed to go back to layout space."""

    path: Path
    geometry: Geometry
    scale: float
    pixels: tuple[int, int]
    window: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "geometry": self.geometry.to_dict(),
            "scale": self.scale,
            "pixels": {"width": self.pixels[0], "height": self.pixels[1]},
            "window": self.window,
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

    def add(self, capability: str, state: str, evidence: str, fix: str = "") -> None:
        self.rows.append(
            {"capability": capability, "state": state, "evidence": evidence, "fix": fix}
        )

    @property
    def healthy(self) -> bool:
        return all(row["state"] != self.MISSING for row in self.rows)

    def to_dict(self) -> dict[str, Any]:
        return {"healthy": self.healthy, "capabilities": self.rows}

    def to_text(self) -> str:
        lines = []
        marks = {self.OK: "ok  ", self.DEGRADED: "deg ", self.MISSING: "MISS"}
        for row in self.rows:
            line = f"{marks.get(row['state'], '?   ')} {row['capability']:<9} {row['evidence']}"
            if row["state"] != self.OK and row["fix"]:
                line += f"\n      fix: {row['fix']}"
            lines.append(line)
        return "\n".join(lines)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)
