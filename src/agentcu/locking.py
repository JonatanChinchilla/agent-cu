"""Cross-process locking for the pointer.

`threading.RLock` only serialises threads inside one interpreter, so it does nothing for
the case that actually matters: two `cu` processes (an agent looping clicks while another
task nudges the cursor) fighting over one relative-motion device. Each closed loop reads
`hyprctl cursorpos` as its own feedback, so a competing process looks exactly like a stuck
cursor and every loop burns its budget.

`flock(2)` on a file under the scratch directory is the cheapest lock the kernel offers,
survives a crashing holder (the fd closes), and needs no daemon. The pointer is a
machine-wide resource, so the lock is too.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

try:  # POSIX only; the desktop driver has no Windows story.
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX
    fcntl = None  # type: ignore[assignment]


@contextlib.contextmanager
def pointer_lock(path: Path, timeout: float = 30.0) -> Iterator[bool]:
    """Serialise pointer use across processes by `flock`ing `path`.

    Yields True when the lock was taken and False when it could not be within `timeout`
    (or the platform has no `fcntl`). A caller that gets False still proceeds: refusing to
    click because another process is busy would be worse than a degraded loop, and the
    existing tolerance/budget handles the degraded case.
    """
    if fcntl is None:  # pragma: no cover - non-POSIX
        yield False
        return

    import time

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + max(timeout, 0.0)
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(0.05)
        yield True
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(handle, fcntl.LOCK_UN)
        os.close(handle)


__all__ = ["pointer_lock"]
