"""Cross-process locking for the pointer.

`threading.RLock` only serialises threads inside one interpreter, so it does nothing for
the case that actually matters: two `cu` processes (an agent looping clicks while another
task nudges the cursor) fighting over one relative-motion device. Each closed loop reads
`hyprctl cursorpos` as its own feedback, so a competing process looks exactly like a stuck
cursor and every loop burns its budget.

`flock(2)` on a file under the state directory is the cheapest lock the kernel offers,
survives a crashing holder (the fd closes), and needs no daemon. The pointer is a
machine-wide resource, so the lock path is machine-wide too, never the per-call capture
directory.
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

try:  # POSIX only; the desktop driver has no Windows story.
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX
    fcntl = None  # type: ignore[assignment]


def default_lock_path() -> Path:
    """A machine-wide, per-user path for the pointer lock.

    Deliberately not derived from `Session.scratch`, which is configurable per call: two
    processes would then take turns on two different files and never actually cooperate.
    """
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(Path.home(), ".local", "state")
    return Path(state) / "agent-cu" / "pointer.lock"


@dataclass(frozen=True)
class PointerLease:
    """What the caller got: whether the lock is held, and who holds it if not."""

    held: bool
    holder: str = ""

    def __bool__(self) -> bool:
        return self.held


def _flock(handle: int, *, blocking: bool) -> bool:
    flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)  # type: ignore[union-attr]
    try:
        fcntl.flock(handle, flags)  # type: ignore[union-attr]
        return True
    except OSError:
        return False


def _read_holder(handle: int) -> str:
    """Best-effort identifier of the process holding the lock, for the error message."""
    try:
        os.lseek(handle, 0, os.SEEK_SET)
        raw = os.read(handle, 64).decode("utf-8", "replace").strip()
    except OSError:
        return ""
    return f"pid {raw}" if raw.isdigit() else ""


@contextmanager
def pointer_lock(
    path: Path | None = None,
    timeout: float = 30.0,
) -> Iterator[PointerLease]:
    """Serialise pointer use across processes by `flock`ing `path`.

    Yields a `PointerLease`. When the lock cannot be taken within `timeout` the lease says
    `held=False` and names the holder, and the caller is expected to refuse rather than
    proceed: a second closed loop running concurrently reads its rival's motion as a stuck
    cursor, so the honest answer is "busy", not silent corruption.
    """
    if fcntl is None:  # pragma: no cover - non-POSIX
        yield PointerLease(held=True, holder="")
        return

    target = Path(path) if path is not None else default_lock_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(target, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + max(timeout, 0.0)
        while not _flock(handle, blocking=False):
            if time.monotonic() >= deadline:
                yield PointerLease(held=False, holder=_read_holder(handle))
                return
            time.sleep(0.05)
        # Advertise who holds it, so the next process can say so instead of guessing.
        with suppress(OSError):
            os.lseek(handle, 0, os.SEEK_SET)
            os.ftruncate(handle, 0)
            os.write(handle, str(os.getpid()).encode())
        try:
            yield PointerLease(held=True)
        finally:
            with suppress(OSError):
                os.lseek(handle, 0, os.SEEK_SET)
                os.ftruncate(handle, 0)
    finally:
        if handle is not None:
            with suppress(OSError):
                fcntl.flock(handle, fcntl.LOCK_UN)  # type: ignore[union-attr]
            os.close(handle)


__all__ = ["PointerLease", "default_lock_path", "pointer_lock"]
