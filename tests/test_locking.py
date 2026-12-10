"""The cross-process pointer lock (ADR 0002 amendment).

A `threading.RLock` cannot serialise two `cu` processes; these tests prove the `flock`
can, including the real fork case, and that a lock that cannot be taken degrades instead
of refusing the click.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

from agentcu.locking import pointer_lock


def test_the_lock_is_reentrant_within_one_process(tmp_path):
    path = tmp_path / "pointer.lock"
    with pointer_lock(path) as first:
        assert first is True
        with pointer_lock(path, timeout=0.5) as second:
            # flock is per open file description, so a second handle in the same process
            # WOULD block; the in-process RLock in Session is what makes this reentrant.
            # This test documents that `pointer_lock` alone is not reentrant: it must not
            # deadlock the caller, so the inner attempt fails fast and says so.
            assert second is False


def test_a_held_lock_makes_a_second_taker_wait_and_then_fail(tmp_path):
    path = tmp_path / "pointer.lock"
    with pointer_lock(path):
        started = time.monotonic()
        with pointer_lock(path, timeout=0.3) as held:
            waited = time.monotonic() - started
        assert held is False
        assert waited >= 0.25, "the failure must come after the timeout, not instantly"


def test_a_real_second_process_cannot_take_the_lock(tmp_path):
    """The case a thread lock cannot cover: a different interpreter."""
    path = tmp_path / "pointer.lock"
    holder = textwrap.dedent(
        """
        import sys, time
        sys.path.insert(0, sys.argv[2])
        from pathlib import Path
        from agentcu.locking import pointer_lock
        with pointer_lock(Path(sys.argv[1])) as held:
            print("held", held, flush=True)
            time.sleep(5)
        """
    )
    src = str(Path(__file__).resolve().parents[1] / "src")
    process = subprocess.Popen(
        [sys.executable, "-c", holder, str(path), src],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout.readline().strip() == "held True"
        with pointer_lock(path, timeout=0.4) as held:
            assert held is False, "a second process took a lock another process holds"
    finally:
        process.terminate()
        process.wait(timeout=5)


def test_the_lock_releases_even_when_the_body_raises(tmp_path):
    path = tmp_path / "pointer.lock"
    try:
        with pointer_lock(path):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    with pointer_lock(path, timeout=0.2) as held:
        assert held is True
