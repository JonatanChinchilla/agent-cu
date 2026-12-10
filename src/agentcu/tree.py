"""The AT-SPI adapter: an opportunistic `Tree`, GTK-only on this desktop.

Elements are addressed by their index path from the application root (`0/1/2`), which is
stable for as long as the application's widget structure is. Extents are reported but
marked untrusted when zero, because GTK often answers 0,0 — act through element actions,
not coordinates.
"""

from __future__ import annotations

from collections.abc import Sequence

from .errors import MissingCapability
from .model import Element, Geometry, Window

KNOWN_ACTIONS = {
    "click": "activate",
    "press": "activate",
    "activate": "activate",
    "toggle": "toggle",
}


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
        for part in path.split("/"):
            if part in ("", "0"):
                continue
            try:
                node = node.get_child_at_index(int(part))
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
