"""Shared fakes: a whole desktop behind the ports, so the suite never touches the real one."""

from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agentcu.model import Element, Geometry, Monitor, Window  # noqa: E402
from agentcu.session import Session  # noqa: E402
from tests.fixtures import hyprland  # noqa: E402


def load_windows() -> list[Window]:
    import json

    return [Window.from_hypr(entry) for entry in json.loads(hyprland.CLIENTS_JSON)]


#: The one monitor this workstation has: DP-1, 3840x2160 PHYSICAL at scale 1.6, so its
#: logical window is 2400x1350 (the pointer really does clamp at 2399x1350 — ADR 0006).
#: Captured `hyprctl monitors -j` gives physical width/height + scale; `Monitor.from_hypr`
#: divides. A dual-monitor layout is built per test (see `DP2`).
DP1 = Monitor(name="DP-1", id=1, geometry=Geometry(0, 0, 2400, 1350), scale=1.6, focused=True)
#: A second output to the left at scale 1.0, where physical == logical.
DP2 = Monitor(name="DP-2", id=0, geometry=Geometry(-1920, 0, 1920, 1080), scale=1.0)


class FakeHypr:
    """A `Windows` + `Monitors` + cursor-position adapter with the real precedence rules."""

    def __init__(
        self,
        windows: list[Window] | None = None,
        cursor: tuple[int, int] = (669, 409),
        monitors: list[Monitor] | None = None,
    ):
        self._windows = windows if windows is not None else load_windows()
        self._cursor = cursor
        self._monitors = monitors if monitors is not None else [DP1]
        self._active_address = "0x556e2e8b65e0"
        self.focus_calls: list[str] = []
        self.repl_scripts: list[str] = []

    def clients(self):
        return [w for w in self._windows if w.mapped]

    def active(self):
        for window in self._windows:
            if window.address == self._active_address:
                return window
        return None

    def focus(self, window: Window) -> None:
        self.focus_calls.append(window.address)
        self.repl_scripts.append(
            f'hl.dispatch(hl.dsp.focus({{window = "address:{window.address}"}}))'
        )
        self._active_address = window.address

    def monitors(self):
        return list(self._monitors)

    def desktop(self):
        from agentcu.model import Desktop

        return Desktop(tuple(self.monitors()))

    def scale_for(self, window=None):
        return self.desktop().scale_for(window)

    def desktop_geometry(self):
        box = self.desktop().bounding_box()
        return (box.x, box.y, box.width, box.height)

    def replace(self, windows: list[Window]) -> None:
        """Swap the window list, as a workspace switch or a minimise would."""
        self._windows = windows

    def cursor(self):
        return self._cursor

    def set_cursor(self, x, y):
        self._cursor = (x, y)

    def available(self):
        return True, "fake hyprctl; 3 clients, 1 monitor(s)"


class FakeCursor:
    """A `Cursor` whose motion gain is non-linear, so a one-shot move cannot pass.

    `created`/`destroyed` count open/close so a test can prove the pointer devices do not
    leak across calls (ADR 0002, issue #4).
    """

    def __init__(self, hypr: FakeHypr, gain: float = 0.5) -> None:
        self.hypr = hypr
        self.gain = gain
        self.speed = 1.0
        self.moves: list[tuple[int, int]] = []
        self.clicks: list[str] = []
        self.created = 0
        self.destroyed = 0
        self._open = False

    @property
    def open_count(self) -> int:
        return self.created - self.destroyed

    def open(self):
        if not self._open:
            self._open = True
            self.created += 1
        return self

    def close(self):
        if self._open:
            self._open = False
            self.destroyed += 1

    def available(self):
        return True, "/dev/uinput writable (fake)"

    def position(self):
        return self.hypr.cursor()

    def move_relative(self, dx: int, dy: int):
        self.moves.append((dx, dy))
        x, y = self.hypr.cursor()
        # libinput-ish: sub-linear, plus a constant one-pixel bias.
        self.hypr.set_cursor(x + int(dx * self.gain) + (1 if dx > 0 else -1 if dx < 0 else 0),
                             y + int(dy * self.gain) + (1 if dy > 0 else -1 if dy < 0 else 0))

    def click(self, button: str = "left"):
        self.clicks.append(button)


def fake_png(width: int, height: int) -> bytes:
    """A minimal but structurally valid PNG of the given size.

    `png_size` walks the chunk stream and refuses a signature-only stub, so fakes that
    claim a rasterised size must write a header that agrees with it.
    """
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    ihdr = struct.pack(">I", len(header)) + b"IHDR" + header + struct.pack(">I", zlib.crc32(b"IHDR" + header))
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return b"\x89PNG\r\n\x1a\n" + ihdr + iend


class FakeScreen:
    """A grim fake that writes a *valid* 1x1 PNG and reports the rasterised size."""

    def __init__(self, scale: float = 1.6) -> None:
        self.scale = scale
        self.calls: list[tuple[str, Path, float | None]] = []

    def available(self):
        return True, "grim present (fake)"

    def capture(self, geometry: Geometry, out: Path, scale: float | None = None):
        effective = scale if scale is not None else self.scale
        self.calls.append((geometry.as_grim(), out, scale))
        out.parent.mkdir(parents=True, exist_ok=True)
        # grim rasterises with floor, observed on this monitor: 1296*1.6 = 2073.6 ->
        # 2073 and 958*1.6 = 1532.8 -> 1532. round() would give one pixel too many.
        pixels = (math.floor(geometry.width * effective), math.floor(geometry.height * effective))
        out.write_bytes(fake_png(*pixels))
        return pixels


class FakeKeyboard:
    def __init__(self) -> None:
        self.typed: list[str] = []
        self.pressed: list[str] = []
        self.chords: list[tuple[tuple[str, ...], str]] = []

    def available(self):
        return True, "wtype present (fake)"

    def type_text(self, text: str):
        self.typed.append(text)

    def press(self, key: str):
        self.pressed.append(key)

    def chord(self, modifiers, key: str):
        self.chords.append((tuple(modifiers), key))


class FakeTree:
    def __init__(self) -> None:
        self.invocations: list[tuple[str, str, str | None]] = []
        self.texts: list[tuple[str, str, str]] = []

    def available(self):
        return True, "session bus ok; 2 application(s); GTK only"

    def elements(self, window: Window, depth: int = 6):
        return [
            Element(path="0", role="frame", name=window.title, children=1, geometry=window.geometry),
            Element(path="0/0", role="push button", name="OK", actions=("click",), children=0),
            Element(path="0/1", role="entry", name="", editable=True, children=0),
        ]

    def invoke(self, window: Window, path: str, action: str | None = None):
        self.invocations.append((window.address, path, action))

    def set_text(self, window: Window, path: str, text: str):
        self.texts.append((window.address, path, text))


class FakeReader:
    def __init__(self, text: str = "Sleeping (Lofi)\nPlay") -> None:
        self._text = text

    def available(self):
        return True, "tesseract present (fake)"

    def text(self, image: Path):
        return self._text

    def words(self, image: Path):
        return [{"text": "Play", "confidence": 97.0, "x": 10, "y": 20, "width": 40, "height": 14}]


@pytest.fixture
def desktop():
    """A Session over fakes, plus the fakes themselves for assertions."""
    hypr = FakeHypr()
    cursor = FakeCursor(hypr)
    screen = FakeScreen()
    keyboard = FakeKeyboard()
    tree = FakeTree()
    reader = FakeReader()
    session = Session(
        hypr=hypr,
        screen=screen,
        keyboard=keyboard,
        tree=tree,
        reader=reader,
        cursor=cursor,
        scratch=Path("/tmp/agent-cu-tests"),
    )
    return {
        "session": session,
        "hypr": hypr,
        "cursor": cursor,
        "screen": screen,
        "keyboard": keyboard,
        "tree": tree,
        "reader": reader,
    }
