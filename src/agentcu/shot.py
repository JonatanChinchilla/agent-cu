"""The grim adapter: pixels for the whole desktop, one window, or a rectangle.

`grim -g "x,y wxh"` multiplies the region by the monitor scale, so the PNG's pixel size
is not the logical size. The `Shot` reports both, which is how a caller maps an image
coordinate back to a desktop coordinate.
"""

from __future__ import annotations

import struct
from pathlib import Path

from .errors import MissingCapability
from .model import Geometry
from .proc import have, run


def png_size(path: Path) -> tuple[int, int]:
    """Read width and height out of a PNG's IHDR chunk."""
    with path.open("rb") as handle:
        header = handle.read(33)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise MissingCapability(f"{path} is not a readable PNG", capability="shot")
    width, height = struct.unpack(">II", header[16:24])
    return (int(width), int(height))


class Grim:
    """A `Screen` over grim."""

    def __init__(self, binary: str = "grim") -> None:
        self.binary = binary

    def available(self) -> tuple[bool, str]:
        if not have(self.binary):
            return False, "grim is not installed"
        return True, f"{self.binary} present"

    def capture(self, geometry: Geometry, out: Path, scale: float | None = None) -> tuple[int, int]:
        out.parent.mkdir(parents=True, exist_ok=True)
        argv = [self.binary, "-g", geometry.as_grim()]
        if scale is not None and scale > 0:
            argv += ["-s", f"{scale:g}"]
        argv.append(str(out))
        run(argv, capability="shot", timeout=30.0)
        if not out.exists() or out.stat().st_size == 0:
            raise MissingCapability(
                "grim produced no file (is the region off-screen?)", capability="shot"
            )
        return png_size(out)
