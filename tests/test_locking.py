"""The cross-process pointer lock (ADR 0002 amendment).

A `threading.RLock` cannot serialise two `cu` processes; these tests prove the `flock`
can, including the real fork case, that an unacquirable lock is reported (not ignored),
and that the lock is released even when the body raises.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

from agentcu.locking import default_lock_path, pointer_lock
from agentcu.session import Session


def test_the_lock_path_is_shared_by_default_not_derived_from_scratch(tmp_path):
    """Two Sessions with different scratch dirs must still contend for one pointer."""
    import os

    a = Session.local(scratch=tmp_path / "a")
    b = Session.local(scratch=tmp_path / "b")
    assert a.scratch != b.scratch
    assert a.pointer_lock_path == b.pointer_lock_path == default_lock_path()
    assert Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) in (
        default_lock_path().parents
    )


def test_pointer_lock_is_not_reentrant_so_session_wraps_it_in_a_thread_lock(tmp_path):
    """Documents the asymmetry: `flock` is per open file description, the RLock is not."""
    path = tmp_path / "pointer.lock"
    with pointer_lock(path) as first:
        assert first.held
        with pointer_lock(path, timeout=0.3) as second:
            assert second.held is False
            assert second.holder == f"pid {__import__('os').getpid()}" or second.holder.startswith(
                "pid "
            )


def test_a_held_lock_makes_a_second_taker_wait_and_then_fail(tmp_path):
    path = tmp_path / "pointer.lock"
    with pointer_lock(path):
        started = time.monotonic()
        with pointer_lock(path, timeout=0.3) as lease:
            waited = time.monotonic() - started
        assert lease.held is False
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
        with pointer_lock(Path(sys.argv[1])) as lease:
            print("held", lease.held, flush=True)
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
        with pointer_lock(path, timeout=0.4) as lease:
            assert lease.held is False, "a second process took a lock another process holds"
            assert lease.holder.startswith("pid "), lease.holder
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
    with pointer_lock(path, timeout=0.2) as lease:
        assert lease.held is True


def test_a_busy_lock_raises_pointer_busy_instead_of_running_anyway(tmp_path):
    """The finding from Codex's second pass: a timeout must not silently degrade."""
    from agentcu.errors import PointerBusy
    from tests.conftest import (
        FakeCursor,
        FakeHypr,
        FakeKeyboard,
        FakeReader,
        FakeScreen,
        FakeTree,
    )

    path = tmp_path / "pointer.lock"
    session = Session(
        hypr=FakeHypr(),
        screen=FakeScreen(),
        keyboard=FakeKeyboard(),
        tree=FakeTree(),
        reader=FakeReader(),
        cursor=FakeCursor(FakeHypr()),
        scratch=tmp_path,
        pointer_timeout=0.3,
        pointer_lock_path=path,
    )
    with pointer_lock(path, timeout=1.0) as outer:
        assert outer.held
        with __import__("pytest").raises(PointerBusy) as caught:
            session.move(100, 100)
    assert caught.value.holder.startswith("pid ")
    assert caught.value.waited == 0.3
    assert "pointer is busy" in str(caught.value)
    assert caught.value.capability == "pointer"


def test_click_and_move_both_refuse_a_busy_pointer(tmp_path):
    from agentcu.errors import PointerBusy
    from tests.conftest import (
        FakeCursor,
        FakeHypr,
        FakeKeyboard,
        FakeReader,
        FakeScreen,
        FakeTree,
    )

    path = tmp_path / "pointer.lock"
    hypr = FakeHypr()
    session = Session(
        hypr=hypr,
        screen=FakeScreen(),
        keyboard=FakeKeyboard(),
        tree=FakeTree(),
        reader=FakeReader(),
        cursor=FakeCursor(hypr),
        scratch=tmp_path,
        pointer_timeout=0.2,
        pointer_lock_path=path,
    )
    with pointer_lock(path, timeout=1.0):
        for call in (lambda: session.move(10, 10), lambda: session.click("class:herdr-app")):
            with __import__("pytest").raises(PointerBusy):
                call()
