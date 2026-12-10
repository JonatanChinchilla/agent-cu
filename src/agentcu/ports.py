"""Ports: the seams every desktop backend plugs into.

Tests drive `Session` with fakes implementing these; nothing above this module
knows whether the bytes came from `hyprctl`, `grim`, `wtype` or `uinput`.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, runtime_checkable

from .model import Desktop, Element, Geometry, Monitor, Window


@runtime_checkable
class Windows(Protocol):
    """Truth about toplevels: the `windows` capability."""

    def clients(self) -> Sequence[Window]: ...

    def active(self) -> Window | None: ...

    def focus(self, window: Window) -> None: ...


@runtime_checkable
class Monitors(Protocol):
    """Layout coordinates and scale factors.

    `desktop()` is the single authority for scale and monitor geometry; callers must not
    re-derive either from a window.
    """

    def monitors(self) -> Sequence[Monitor]: ...

    def desktop(self) -> Desktop: ...


@runtime_checkable
class Screen(Protocol):
    """Pixels: the `shot` capability."""

    def capture(self, geometry: Geometry, out: Path, scale: float | None = None) -> tuple[int, int]:
        """Write a PNG and return its pixel size (width, height)."""


@runtime_checkable
class Cursor(Protocol):
    """A relative pointer that can be read back: the loop in `pointer` needs both."""

    def position(self) -> tuple[int, int]: ...

    @property
    def speed(self) -> float:
        """Logical pixels per unit of emitted relative motion; libinput-dependent."""
        ...

    def move_relative(self, dx: int, dy: int) -> None: ...

    def click(self, button: str) -> None: ...


@runtime_checkable
class Keyboard(Protocol):
    """Text and keys into the focused window: the `keyboard` capability."""

    def type_text(self, text: str) -> None: ...

    def press(self, key: str) -> None: ...

    def chord(self, modifiers: Sequence[str], key: str) -> None: ...


@runtime_checkable
class Tree(Protocol):
    """An opportunistic accessibility tree: the `tree` capability."""

    def elements(self, window: Window, depth: int = 6) -> Sequence[Element]: ...

    def invoke(self, window: Window, path: str, action: str | None = None) -> None: ...

    def set_text(self, window: Window, path: str, text: str) -> None: ...


@runtime_checkable
class Reader(Protocol):
    """Pixels to text: the `ocr` capability."""

    def text(self, image: Path) -> str: ...
