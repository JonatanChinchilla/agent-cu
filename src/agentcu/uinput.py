"""A `Cursor` over /dev/uinput: relative motion and buttons, no root required.

This machine grants the `dev_ia` user read-write access to `/dev/uinput` through an ACL,
so no daemon and no setuid helper are needed. Position is read back from the compositor,
which is what makes the closed loop in `pointer` possible.
"""

from __future__ import annotations

import time
from pathlib import Path

from .errors import MissingCapability

BUTTONS = {"left": "BTN_LEFT", "right": "BTN_RIGHT", "middle": "BTN_MIDDLE"}


def _evdev():
    try:
        import evdev  # noqa: PLC0415 - optional, and importing it opens a fd only on UInput
        from evdev import ecodes
    except ImportError as exc:
        raise MissingCapability(
            "python-evdev is not installed (pacman -S python-evdev)", capability="pointer"
        ) from exc
    return evdev, ecodes


class UInputCursor:
    """Relative pointer injection. `position()` is delegated to the compositor."""

    device_path = "/dev/uinput"

    def __init__(self, hypr, speed: float = 1.0, name: str = "agent-cu-pointer") -> None:
        self.hypr = hypr
        self.speed = float(speed) if speed else 1.0
        self.name = name
        self._device = None
        self._ecodes = None

    # -- lifecycle --------------------------------------------------------

    def open(self) -> "UInputCursor":
        if self._device is not None:
            return self
        path = Path(self.device_path)
        if not path.exists():
            raise MissingCapability(
                f"{path} does not exist; the uinput module is not loaded", capability="pointer"
            )
        if not (path.stat().st_mode & 0o222):
            raise MissingCapability(
                f"{path} is not writable by {Path.home().name}; "
                "add an ACL for this user or a udev rule",
                capability="pointer",
            )
        evdev, ecodes = _evdev()
        capabilities = {
            ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE],
            ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y],
        }
        try:
            self._device = evdev.UInput(capabilities, name=self.name, version=1)
        except PermissionError as exc:
            raise MissingCapability(
                f"permission denied opening {path}: {exc}", capability="pointer"
            ) from exc
        self._ecodes = ecodes
        time.sleep(0.05)  # let the compositor enumerate the new device
        return self

    def close(self) -> None:
        if self._device is not None:
            try:
                self._device.close()
            finally:
                self._device = None

    def __enter__(self) -> "UInputCursor":
        return self.open()

    def __exit__(self, *exc_info) -> None:  # pragma: no cover - trivial
        self.close()

    # -- Cursor -----------------------------------------------------------

    def position(self) -> tuple[int, int]:
        return self.hypr.cursor()

    def move_relative(self, dx: int, dy: int) -> None:
        device, ecodes = self._require()
        if dx:
            device.write(ecodes.EV_REL, ecodes.REL_X, int(dx))
        if dy:
            device.write(ecodes.EV_REL, ecodes.REL_Y, int(dy))
        device.syn()

    def click(self, button: str = "left") -> None:
        device, ecodes = self._require()
        code = getattr(ecodes, BUTTONS.get(button.lower(), "BTN_LEFT"))
        device.write(ecodes.EV_KEY, code, 1)
        device.syn()
        try:
            time.sleep(0.02)
        finally:
            # The release must happen even if the sleep is interrupted, or a caller that
            # Ctrl-Cs mid-click leaves the virtual button held until the device is torn
            # down — and on the desktop that reads as a stuck left mouse button.
            device.write(ecodes.EV_KEY, code, 0)
            device.syn()

    def _require(self):
        if self._device is None or self._ecodes is None:
            raise MissingCapability(
                "the uinput pointer is not open; call open() first", capability="pointer"
            )
        return self._device, self._ecodes

    # -- probe ------------------------------------------------------------

    def available(self) -> tuple[bool, str]:
        path = Path(self.device_path)
        if not path.exists():
            return False, f"{path} missing (modprobe uinput)"
        if not (path.stat().st_mode & 0o222):
            return False, f"{path} not writable by {Path.home().name}"
        try:
            _evdev()
        except MissingCapability as exc:
            return False, str(exc)
        return True, f"{path} writable; python-evdev present"
