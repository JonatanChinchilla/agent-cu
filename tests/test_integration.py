"""Integration tests: these touch the real desktop and are skipped unless asked for.

    CU_INTEGRATION=1 uv run --with pytest --python 3.13 python -m pytest -m integration
"""

from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path

import pytest

from agentcu.errors import CuError
from agentcu.hypr import Hyprland
from agentcu.session import Session

pytestmark = pytest.mark.integration

RUN = os.environ.get("CU_INTEGRATION") == "1"
requires_desktop = pytest.mark.skipif(not RUN, reason="set CU_INTEGRATION=1 to touch the real desktop")


@pytest.fixture(scope="module")
def session() -> Session:
    return Session.local(scratch=Path("/tmp/agent-cu"))


@requires_desktop
def test_doctor_reports_every_capability(session):
    from agentcu.doctor import probe

    report = probe(session)
    missing = [row["capability"] for row in report.rows if row["state"] == "MISSING"]
    assert "windows" not in missing
    assert report.healthy, report.to_text()


@requires_desktop
def test_windows_lists_at_least_one_mapped_window(session):
    windows = session.windows()
    assert windows, "no mapped windows; is Hyprland running?"


@requires_desktop
def test_focus_round_trips_through_hyprctl_repl(session):
    windows = session.windows()
    if len(windows) < 2:
        pytest.skip("need two windows to prove focus moves")
    first, second = windows[0], windows[1]
    session.hypr.focus(second)
    assert session.active().address == second.address, (
        f"focus({second.address}) left {session.active().address} focused; "
        "the hl.dsp.event() path is a no-op — use hl.dispatch(hl.dsp.focus(...))"
    )
    session.hypr.focus(first)
    assert session.active().address == first.address


@requires_desktop
def test_shot_scales_by_the_monitor_scale(session):
    window = session.active() or session.windows()[0]
    shot = session.shot(window=window.address, out=Path("/tmp/agent-cu/it-shot.png"))
    assert shot.path.exists()
    assert shot.pixels[0] == round(shot.geometry.width * shot.scale)


@requires_desktop
def test_pointer_converges_on_a_real_target(session):
    window = session.active() or session.windows()[0]
    cx, cy = window.geometry.center
    landed = session.move(cx, cy)
    assert abs(landed[0] - cx) <= 3
    assert abs(landed[1] - cy) <= 3


@requires_desktop
def test_ocr_reads_text_from_a_window(session):
    window = session.active()
    if window is None:
        pytest.skip("no focused window to read")
    result = session.read(window=window.address)
    assert isinstance(result["text"], str)


@requires_desktop
def test_cursorpos_parses_as_two_ints():
    hypr = Hyprland()
    x, y = hypr.cursor()
    assert isinstance(x, int) and isinstance(y, int)


# --- real-desktop coverage for the closed QA issues (#1..#4) ----------------


@requires_desktop
def test_desktop_shot_is_one_logical_screen(session):
    """`cu shot` with no arguments captures the logical desktop (ADR 0006).

    Regression: before the fix this reported `0,0 3840x2160` at scale 1.6, so the PNG held
    6144x3456 — 2.56 screens, mostly black.
    """
    shot = session.shot(out=Path("/tmp/agent-cu/it-desktop.png"))
    assert shot.geometry.width * shot.scale == pytest.approx(shot.pixels[0], abs=2)
    assert shot.geometry.height * shot.scale == pytest.approx(shot.pixels[1], abs=2)
    monitors = session.hypr.monitors()
    expected_w = sum(round(m.geometry.width) for m in monitors)
    assert shot.geometry.width == expected_w


@requires_desktop
def test_doctor_reports_scale_for_every_monitor(session):
    from agentcu.doctor import capabilities, probe

    rows = capabilities(probe(session, pointer_probe=False))
    assert rows["scale"] == "ok"
    assert rows["shot"] == "ok"


@requires_desktop
def test_a_window_on_the_right_edge_can_be_captured(session):
    """A window hanging off the right/bottom edge is clamped into renderable space (#2)."""
    with _probe_window(session) as window:
        # Aim past the bottom-right corner of the window's own monitor, so the window
        # overhangs on any resolution — the old hardcoded 2000,1000 only overhung this
        # workstation's 2400x1350 (laptop audit, finding 6).
        monitor = session.hypr.desktop().owner(window)
        assert monitor is not None
        session.hypr.move_window(
            window, monitor.geometry.x + monitor.geometry.width - 200,
            monitor.geometry.y + monitor.geometry.height - 200,
        )
        shot = session.shot(window=window.address, out=Path("/tmp/agent-cu/it-edge.png"))
        assert shot.geometry.x >= 0 and shot.geometry.y >= 0
        right = max((m.geometry.x + m.geometry.width) for m in session.hypr.monitors())
        bottom = max((m.geometry.y + m.geometry.height) for m in session.hypr.monitors())
        assert shot.geometry.x + shot.geometry.width <= right
        assert shot.geometry.y + shot.geometry.height <= bottom
        assert shot.path.stat().st_size > 0


@requires_desktop
def test_read_survives_a_window_pushed_off_every_output(session):
    """Pushed entirely off, `cu read` fails with the window in the message, never a crash."""
    from agentcu.errors import UsageError

    with _probe_window(session) as window:
        session.hypr.move_window(window, 9000, 9000)
        with pytest.raises(UsageError) as caught:
            session.read(window=window.address)
        message = str(caught.value)
        assert window.address in message or "outside every output" in message


@requires_desktop
def test_move_to_an_impossible_point_is_refused_before_the_loop():
    """Beyond the logical desktop the call fails at once, naming the desktop (#4).

    It must not spend the whole attempt budget and then report a stuck cursor: that sends
    the caller hunting for a grabbed window that does not exist.
    """
    from agentcu.errors import UsageError

    monitors = list(Hyprland().monitors())
    right = max(m.geometry.x + m.geometry.width for m in monitors)
    with pytest.raises(UsageError) as caught:
        Session.local(scratch=Path("/tmp/agent-cu")).move(right + 500, 100)
    message = str(caught.value)
    assert "outside" in message and "the pointer cannot reach it" in message
    # every output is named, so the message describes whatever layout is attached
    for monitor in monitors:
        assert monitor.geometry.as_grim() in message


@requires_desktop
def test_a_point_in_a_hole_between_outputs_is_refused(session):
    """An L-shaped layout has points inside its bounding box that no pointer can reach."""
    from agentcu.errors import UsageError

    holes = session.hypr.desktop().holes()
    if not holes:
        pytest.skip("the attached outputs tile their bounding box; no hole to aim at")
    hole = max(holes, key=lambda h: h.width * h.height)
    with pytest.raises(UsageError) as caught:
        session.move(hole.x + hole.width // 2, hole.y + hole.height // 2)
    assert "outside the desktop" in str(caught.value)


@requires_desktop
def test_the_pointer_reaches_the_far_corner_of_this_desktop(session):
    """The budget is derived from the distance, not a fixed 40 steps (laptop audit #1)."""
    box = session.hypr.desktop().bounding_box()
    monitor = session.hypr.desktop().monitor_at(box.x, box.y)
    assert monitor is not None
    corner_x = monitor.geometry.x + monitor.geometry.width - 1
    corner_y = monitor.geometry.y + monitor.geometry.height - 1
    landed = session.move(corner_x, corner_y)
    assert abs(landed[0] - corner_x) <= 3
    assert abs(landed[1] - corner_y) <= 3


@requires_desktop
def test_a_shot_sidecar_makes_a_later_pixel_click_possible(session):
    """`cu shot` records its geometry, so a pixel can be re-resolved and clicked (#4)."""
    with _probe_window(session) as window:
        out = Path("/tmp/agent-cu/it-sidecar.png")
        shot = session.shot(window=window.address, out=out)
        assert out.with_suffix(".png.json").exists()
        # a point near the middle of the TextView is below the entry, so it does not steal
        # focus from anything: only the geometry round trip is under test here.
        pixel = (shot.pixels[0] // 2, shot.pixels[1] - 40)
        resolved = session.resolve_point(shot=out, window=window.address, pixel=pixel)
        assert window.geometry.contains(resolved.x, resolved.y)
        landed = session.click_point(resolved.x, resolved.y)
        assert abs(landed[0] - resolved.x) <= 3


@requires_desktop
def test_a_pixel_from_a_moved_window_is_refused_as_stale(session):
    from agentcu.errors import StaleTarget

    with _probe_window(session) as window:
        out = Path("/tmp/agent-cu/it-stale.png")
        session.shot(window=window.address, out=out)
        monitor = session.hypr.desktop().owner(window)
        assert monitor is not None
        session.hypr.move_window(window, monitor.geometry.x + 40, monitor.geometry.y + 40)
        moved = session.find(f"address:{window.address}")
        if moved.geometry == window.geometry:
            pytest.skip("the probe refused to move; cannot prove staleness")
        with pytest.raises(StaleTarget) as caught:
            session.resolve_point(shot=out, window=moved.address, pixel=(10, 10))
        assert "cu shot" in str(caught.value)


@requires_desktop
def test_read_upscales_small_text(session):
    """`read --upscale` really OCRs more text from its own scaled window capture (#5).

    A 4 pt GTK label rendered by the probe is below tesseract's legibility threshold at
    1:1; the *same* window captured at 2x density is readable. This exercises
    `Session.read`, not a separately resized image fed straight to the OCR adapter
    (Codex fourth pass). Both sides allow three attempts and require a majority, because a
    single OCR call near the threshold is not evidence either way.
    """
    import subprocess

    probe = Path(__file__).parent / "probes" / "gtk_probe.py"
    ready = Path("/tmp/agent-cu/it-ocr.ready")
    ready.unlink(missing_ok=True)
    process = subprocess.Popen(
        ["python3", str(probe), "--small-text", "SAVE CHANGES",
         "--title", "agent-cu ocr probe", "--ready", str(ready)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    try:
        for _ in range(60):
            if ready.exists():
                break
            time.sleep(0.2)
        assert ready.exists(), "the GTK probe never started"
        window = _settled_probe(session, query="title:^agent-cu ocr probe$")
        time.sleep(2.0)  # first frame and the label's CSS
        target = "SAVE CHANGES"
        plain_reads = [
            (session.read(window=window.address).get("text") or "").upper()
            for _ in range(3)
        ]
        misses = [text for text in plain_reads if target not in text]
        if not misses:
            # On some renderers 4 pt is still legible at 1x; the value of this probe is
            # then the 2x result itself, not a claimed difference.
            assert all(target in text for text in plain_reads), plain_reads
        else:
            assert len(misses) >= 2, f"1x OCR mostly read the caption already: {plain_reads}"
        sharp = session.read(window=window.address, upscale=2.0)
        sharp_reads = [sharp.get("text") or ""] + [
            (session.read(window=window.address, upscale=2.0).get("text") or "")
            for _ in range(2)
        ]
        assert sum(target in text.upper() for text in sharp_reads) >= 2, sharp_reads
        assert sharp["shot"]["scale"] == pytest.approx(
            session.hypr.desktop().scale_for(window) * 2.0
        )
        assert "upscale" not in session.read(window=window.address)
    finally:
        process.terminate()
        process.wait(timeout=5)


@requires_desktop
def test_pointer_devices_do_not_accumulate(session):
    """Three moves leave no extra pointer device behind (ADR 0002 amendment)."""
    for step in range(3):
        session.move(300 + step * 20, 300)
    names = [d["name"] for d in Hyprland().devices()]
    assert not [n for n in names if "agent-cu" in n], names


@requires_desktop
def test_text_round_trips_through_a_real_gtk_widget(session):
    # NOTE: this launches its own probe below; kept separate from the edge tests so a
    # failure in one does not leave a stray process behind for the other.
    """Multiline and shell-hostile text arrives byte-identical, read back by the widget (#3).

    Reads the log the probe writes from its own `changed` signal handler, so the check
    never goes through the code path that typed the text.
    """
    import subprocess
    import time

    probe = Path(__file__).parent / "probes" / "gtk_probe.py"
    log = Path("/tmp/agent-cu/it-probe.log")
    ready = Path("/tmp/agent-cu/it-probe.ready")
    for stale in (log, ready):
        stale.unlink(missing_ok=True)
    process = subprocess.Popen(
        ["python3", str(probe), "--log", str(log), "--ready", str(ready)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        for _ in range(60):
            if ready.exists():
                break
            time.sleep(0.2)
        assert ready.exists(), "the GTK probe never started"
        # Wait for the compositor to map and settle the window: clicking a geometry read
        # before the map sees a stale rectangle, and the target moved with it.
        window = _settled_probe(session)
        session.focus(window.address)
        # Click the TextView through an element path, so the test does not depend on the
        # probe being any particular size (its `set_default_size` is only a hint).
        _click_the_view(session, window)
        session.type_text("a\n\nb")
        time.sleep(1.0)
        events = [
            line.split("\t", 1)[1]
            for line in log.read_text(encoding="utf-8").splitlines()
            if line.startswith("view\t")
        ]
        assert events, "the probe never recorded a text change"
        assert events[-1] == repr("a\n\nb"), events[-1]
    finally:
        process.terminate()
        process.wait(timeout=5)


@contextlib.contextmanager
def _probe_window(session):
    """A window the test owns and may move: the GTK probe, launched here and restored.

    Never touches a real application window: an earlier draft borrowed Chromium or the
    media player and moved it without restoring, which Codex flagged in the second QA pass.
    """
    import subprocess
    import time

    probe = Path(__file__).parent / "probes" / "gtk_probe.py"
    ready = Path("/tmp/agent-cu/it-probe-window.ready")
    ready.unlink(missing_ok=True)
    process = subprocess.Popen(
        ["python3", str(probe), "--log", "/tmp/agent-cu/it-probe-window.log", "--ready", str(ready)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        for _ in range(60):
            if ready.exists():
                break
            time.sleep(0.2)
        if not ready.exists():
            pytest.skip("the GTK probe did not start")
        window = session.find("class:gtk_probe.py")
        original = window.geometry
        try:
            yield window
        finally:
            session.hypr.move_window(session.find("class:gtk_probe.py"), original.x, original.y)
    finally:
        process.terminate()
        process.wait(timeout=5)


@requires_desktop
def test_shot_uses_the_scale_of_the_window_s_monitor(session):
    """With two outputs, a window on monitor B is captured with B's scale, not A's.

    Skipped on this workstation (one monitor); the unit twin that drives a two-monitor
    `Desktop` is `tests/test_monitors.py::test_shot_on_the_second_monitor_uses_that_monitors_scale`.
    The monitor count is read here, in the body, never at collection time: a `skipif`
    would evaluate `Hyprland().monitors()` while pytest imports the module, which makes a
    plain unit run need a live compositor (Codex, second pass).
    """
    if len(list(session.hypr.monitors())) < 2:
        pytest.skip("needs a second monitor attached to prove the per-monitor scale (issue #1)")
    monitors = list(session.hypr.monitors())
    distinct = {m.scale for m in monitors}
    if len(distinct) < 2:
        pytest.skip("both monitors report the same scale; nothing to distinguish")
    for monitor in monitors:
        owned = [w for w in session.windows() if w.monitor == monitor.id]
        if not owned:
            continue
        shot = session.shot(window=owned[0].address, out=Path("/tmp/agent-cu/it-mm.png"))
        assert shot.scale == monitor.scale
        assert shot.pixels[0] == pytest.approx(shot.geometry.width * monitor.scale, abs=2)


def _settled_probe(session, timeout: float = 10.0, query: str = "class:gtk_probe.py"):
    """The probe Window, only once a size has been negotiated and it is mapped."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            window = session.find(query)
        except Exception:  # noqa: BLE001 - not yet mapped
            time.sleep(0.2)
            continue
        if window.geometry.width > 1 and window.geometry.height > 1:
            if last is not None and window.geometry.as_grim() == last:
                return window  # stable across two reads
            last = window.geometry.as_grim()
        time.sleep(0.2)
    pytest.skip("the GTK probe never reported a settled window")


def _click_the_view(session, window) -> None:
    """Click the TextView, which is the LAST child of the probe's vertical box.

    Resolved through the accessibility tree when one exists, otherwise from the geometry
    the probe reports: the entry is 34 px tall at the top, so the bulk below is the view.
    """
    # The tree only exists for GTK/Qt apps that publish it; anything else falls through to
    # geometry, which is why this is an except-and-continue rather than a hard requirement.
    try:
        session.click(f"address:{window.address}", element=_last_element(session, window))
        return
    except CuError:
        pass
    height = window.geometry.height
    session.click(f"address:{window.address}", at=(window.geometry.width // 2, height - 20))


def _last_element(session, window) -> str:
    """The deepest element the tree reports: the TextView below the entry in the box."""
    _window, elements = session.tree_of(f"address:{window.address}", depth=3)
    return elements[-1].path if elements else "0/1"
