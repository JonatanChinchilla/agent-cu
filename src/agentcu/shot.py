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

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
#: signature 8 + IHDR length/type 8 + IHDR data 13 + IHDR CRC 4 + IEND length/type/CRC 12
_MINIMAL_PNG = 8 + 8 + 13 + 4 + 12


def png_size(path: Path) -> tuple[int, int]:
    """Read width and height out of a PNG's IHDR chunk, having checked the chunk stream.

    A truncated download also starts with the 8-byte signature and has 24 bytes, so the
    signature alone would accept a file no decoder can open. Walk the chunk headers
    (length, type, data, CRC) far enough to confirm the IHDR is complete and that the
    stream ends with the mandatory empty IEND; only then is the size trusted.
    """
    data = path.read_bytes()
    if len(data) < _MINIMAL_PNG or data[:8] != _PNG_SIGNATURE:
        raise MissingCapability(f"{path} is not a readable PNG", capability="shot")
    offset = 8
    width = height = None
    complete = False
    while offset + 8 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        kind = data[offset + 4 : offset + 8]
        end = offset + 8 + length
        if end + 4 > len(data):
            break  # a chunk that overruns the file: truncation
        if kind == b"IHDR":
            if length != 13:
                raise MissingCapability(f"{path} has a malformed IHDR", capability="shot")
            width, height = struct.unpack(">II", data[offset + 8 : offset + 16])
        if kind == b"IEND":
            complete = True
            break
        offset = end + 4  # skip the chunk CRC
    if width is None or height is None:
        raise MissingCapability(f"{path} has no IHDR chunk", capability="shot")
    if not complete:
        raise MissingCapability(
            f"{path} is a truncated PNG ({len(data)} bytes, no IEND): the capture did not finish",
            capability="shot",
        )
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
        # Leave nothing stale behind: grim sometimes exits 0 without writing when the
        # region does not intersect an output, and a previous PNG would be read as the
        # result. The caller gets the real pixel size from the file we just wrote.
        out.unlink(missing_ok=True)
        run(argv, capability="shot", timeout=30.0)
        if not out.exists() or out.stat().st_size == 0:
            raise MissingCapability(
                f"grim produced no image for {geometry.as_grim()}; "
                "the region may be entirely off-screen",
                capability="shot",
            )
        return png_size(out)
