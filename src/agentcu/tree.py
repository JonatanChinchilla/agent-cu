"""The AT-SPI adapter: an opportunistic `Tree`, GTK-only on this desktop.

Elements are addressed by their index path from the application root (`0/1/2`), which is
stable for as long as the application's widget structure is. Extents are reported but
marked untrusted when zero, because GTK often answers 0,0 — act through element actions,
not coordinates.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from .errors import MissingCapability
from .model import Element, Geometry, Window

# libatspi calls g_error() (which aborts the process, uncatchable from Python) when it
# cannot reach the accessibility bus, so `get_desktop()` must never be called on a host
# whose bus is unreachable. Check the bus here, in pure Python, first:
#   1. AT_SPI_BUS_ADDRESS names it directly, when a caller set it.
#   2. Otherwise the desktop's session bus hands it out at org.a11y.Bus.GetAddress.
#   3. Failing both, the well-known socket under XDG_RUNTIME_DIR is the last witness.
ATSPI_SOCKET_DIR = "at-spi"
_DBUS_HEADER = 16  # bytes: endian, type, flags, version, body length, then the header

KNOWN_ACTIONS = {
    "click": "activate",
    "press": "activate",
    "activate": "activate",
    "toggle": "toggle",
}


def _session_bus_path() -> Path | None:
    """The desktop session bus socket, without importing anything."""
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if address.startswith("unix:path="):
        return Path(address.removeprefix("unix:path=").split(",", 1)[0])
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        candidate = Path(runtime) / "bus"
        if candidate.exists():
            return candidate
    return None


def _dotted_name(value: bytes) -> bytes:
    """Marshal a D-Bus object path/interface name: length, name, NUL, alignment."""
    raw = value + b"\x00"
    out = len(raw).to_bytes(4, "little") + raw
    return out + b"\x00" * (-len(out) % 8)


def _bus_can_reach(path: Path) -> bool:
    """Ask org.freedesktop.DBus on the session bus whether org.a11y.Bus is there.

    One `Hello` and one `NameHasOwner`, hand-marshalled, so the check costs no
    dependency and cannot itself abort the process. Any doubt reads as "no".
    """
    import socket
    import struct

    def message(serial: int, member: bytes, body: bytes = b"", signature: bytes = b"") -> bytes:
        header = (
            b"l" + struct.pack("<I", 1)          # little-endian protocol 1
            + bytes([1])                          # method call
            + bytes([0])                          # no flags
            + bytes([1])                          # protocol version
            + struct.pack("<I", len(body))        # body length
            + struct.pack("<I", serial)           # serial
            + struct.pack("<I", len(signature) + 1) + signature + b"\x00"
            + struct.pack("<I", 1) + b"o\x00" + _dotted_name(b"/org/freedesktop/DBus")
            + struct.pack("<I", 1) + b"s\x00" + _dotted_name(b"org.freedesktop.DBus")
            + struct.pack("<I", 1) + b"s\x00" + _dotted_name(member)
        )
        return b"l" + struct.pack("<I", len(header)) + header + body

    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(2.0)
        sock.connect(str(path))
    except OSError:
        return False
    try:
        sock.sendall(message(1, b"Hello"))
        reply = sock.recv(4096)
        if len(reply) < _DBUS_HEADER + 4:
            return False
        serial = struct.unpack("<I", reply[8:12])[0]
        # The unique name is the body of Hello; its existence proves a real bus.
        sock.sendall(message(2, b"NameHasOwner", b"o\x00" + _dotted_name(b"org.a11y.Bus")))
        reply = sock.recv(4096)
        if len(reply) <= _DBUS_HEADER:
            return False
        # A reply with a non-error type (2 = method return) carries the boolean true.
        if reply[1] != 2:
            return False
        body = reply[_DBUS_HEADER:]
        return bool(body and body[-1])
    except Exception:  # noqa: BLE001 - any doubt is "not reachable"
        return False
    finally:
        sock.close()


def bus_reachable() -> tuple[bool, str]:
    """Whether the accessibility bus looks reachable, so libatspi can be touched."""
    direct = os.environ.get("AT_SPI_BUS_ADDRESS")
    if direct:
        return True, f"AT_SPI_BUS_ADDRESS={direct}"
    session = _session_bus_path()
    if session is not None and _bus_can_reach(session):
        return True, "org.a11y.Bus is present on the session bus"
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    socket_dir = Path(runtime) / ATSPI_SOCKET_DIR if runtime else None
    if socket_dir is not None and socket_dir.exists():
        return True, f"accessibility sockets under {socket_dir}"
    return False, (
        "accessibility bus unreachable (no org.a11y.Bus on the session bus and no "
        f"{socket_dir or 'at-spi'} sockets); libatspi would abort — skipping the tree probe"
    )


def _atspi():
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi  # noqa: PLC0415 - optional dependency
    except (ImportError, ValueError) as exc:
        raise MissingCapability(
            "pygobject with Atspi typelib is not available "
            "(install python-gobject and at-spi2-core)",
            capability="tree",
        ) from exc
    return Atspi


class AtspiTree:
    """A `Tree` over the session accessibility bus."""

    def __init__(self) -> None:
        self._atspi = None

    @property
    def atspi(self):
        if self._atspi is None:
            self._atspi = _atspi()
        return self._atspi

    # -- discovery --------------------------------------------------------

    def available(self) -> tuple[bool, str]:
        reachable, why = bus_reachable()
        if not reachable:
            return False, why
        try:
            atspi = self.atspi
            desktop = atspi.get_desktop(0)
            count = desktop.get_child_count()
        except MissingCapability as exc:
            return False, str(exc)
        except Exception as exc:  # noqa: BLE001 - any gi failure is the same verdict
            return False, f"accessibility bus unreachable: {exc}"
        if count == 0:
            return False, "session accessibility bus answered but has no applications"
        return True, f"session bus ok; {count} application(s); GTK only"

    def _application_for(self, window: Window):
        """Find the AT-SPI application that owns `window`, by pid then by name."""
        atspi = self.atspi
        desktop = atspi.get_desktop(0)
        applications = []
        for index in range(desktop.get_child_count()):
            child = desktop.get_child_at_index(index)
            if child is None:
                continue
            applications.append(child)
            try:
                if window.pid and child.get_process_id() == window.pid:
                    return child
            except Exception:  # noqa: BLE001 - a broken node is not a match
                continue
        wanted = window.class_.casefold()
        for child in applications:
            for candidate in (child.get_name() or "",):
                if candidate.casefold() in wanted or wanted in candidate.casefold():
                    return child
        raise MissingCapability(
            f"no accessibility tree for {window.class_!r} (pid {window.pid}); "
            "only GTK applications publish one — fall back to `cu shot` + `cu read`",
            capability="tree",
        )

    # -- Tree -------------------------------------------------------------

    def elements(self, window: Window, depth: int = 6) -> Sequence[Element]:
        root = self._application_for(window)
        found: list[Element] = []
        self._walk(root, "0", 0, max(depth, 0), found)
        return found

    def _walk(self, node, path: str, level: int, max_depth: int, out: list[Element]) -> None:
        out.append(self._describe(node, path))
        if level >= max_depth:
            return
        try:
            count = node.get_child_count()
        except Exception:  # noqa: BLE001 - leaf
            return
        for index in range(count):
            try:
                child = node.get_child_at_index(index)
            except Exception:  # noqa: BLE001 - skip unreadable child
                continue
            if child is None:
                continue
            self._walk(child, f"{path}/{index}", level + 1, max_depth, out)

    def _describe(self, node, path: str) -> Element:
        try:
            role = node.get_role_name() or "unknown"
        except Exception:  # noqa: BLE001
            role = "unknown"
        try:
            name = node.get_name() or ""
        except Exception:  # noqa: BLE001
            name = ""
        actions: tuple[str, ...] = ()
        try:
            action_iface = node.get_action_iface() if hasattr(node, "get_action_iface") else None
            if action_iface is not None:
                actions = tuple(
                    action_iface.get_action_name(i) for i in range(action_iface.n_actions)
                )
        except Exception:  # noqa: BLE001
            actions = ()
        editable = False
        try:
            editable = bool(node.get_editable_text_iface())
        except Exception:  # noqa: BLE001
            editable = False
        geometry = None
        try:
            atspi = self.atspi
            extents = node.get_extents(atspi.CoordType.SCREEN)
            geometry = Geometry(int(extents.x), int(extents.y), int(extents.width), int(extents.height))
        except Exception:  # noqa: BLE001
            geometry = None
        try:
            children = int(node.get_child_count())
        except Exception:  # noqa: BLE001
            children = 0
        return Element(
            path=path,
            role=role,
            name=name,
            actions=actions,
            editable=editable,
            geometry=geometry,
            children=children,
        )

    # -- actions ----------------------------------------------------------

    def _node_at(self, window: Window, path: str):
        root = self._application_for(window)
        node = root
        # Paths are the walk's own form: "0" is the root, "0/1/2" is child 2 of child 1.
        # Only the leading component names the root and is skipped; every component after
        # it is an index, including "0". A bare "0/0" must therefore descend into child 0,
        # not return the root — skipping every "0" resolves `cu click --element 0/0` to the
        # wrong node (and "0/0/1" to a sibling instead of a child of child 0).
        parts = [part for part in path.split("/") if part != ""]
        if parts and parts[0] == "0":
            parts = parts[1:]
        elif parts and parts[0] != "0":
            raise MissingCapability(
                f"element path {path} is not an AT-SPI path (it must start at the root, "
                'like "0/1/2")',
                capability="tree",
            )
        for part in parts:
            try:
                index = int(part)
            except ValueError as exc:
                raise MissingCapability(
                    f"element path {path} has a non-numeric component {part!r}",
                    capability="tree",
                ) from exc
            try:
                node = node.get_child_at_index(index)
            except Exception as exc:  # noqa: BLE001
                raise MissingCapability(
                    f"element path {path} is stale under {window.class_!r}: {exc}",
                    capability="tree",
                ) from exc
            if node is None:
                raise MissingCapability(
                    f"element path {path} does not exist under {window.class_!r}",
                    capability="tree",
                )
        return node

    def invoke(self, window: Window, path: str, action: str | None = None) -> None:
        node = self._node_at(window, path)
        action_iface = node.get_action_iface() if hasattr(node, "get_action_iface") else None
        if action_iface is None:
            raise MissingCapability(
                f"element {path} exposes no action; click it by coordinates instead",
                capability="tree",
            )
        wanted = KNOWN_ACTIONS.get((action or "click").lower(), action or "click")
        names = [action_iface.get_action_name(i) for i in range(action_iface.n_actions)]
        for index, name in enumerate(names):
            if name == wanted:
                action_iface.do_action(index)
                return
        action_iface.do_action(0)

    def set_text(self, window: Window, path: str, text: str) -> None:
        node = self._node_at(window, path)
        try:
            editable = node.get_editable_text_iface()
        except Exception as exc:  # noqa: BLE001
            raise MissingCapability(
                f"element {path} is not editable: {exc}", capability="tree"
            ) from exc
        if editable is None:
            raise MissingCapability(f"element {path} is not editable", capability="tree")
        editable.set_text_contents(text)
