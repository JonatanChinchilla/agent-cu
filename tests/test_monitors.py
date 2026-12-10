"""Multi-monitor layout and workspace switches (issue #1).

The driver was built on one 4K monitor at scale 1.6. These tests pin down what it claims
once a second output (at a different scale) exists, and what focusing a window on another
workspace does to `windows()` — without a second monitor attached, by driving `Desktop`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentcu.model import Desktop, Geometry, Monitor
from tests.conftest import DP1, DP2, FakeHypr, load_windows


def _second_monitor_window():
    """The chromium window of the fixture, respelled on DP-2 (scale 1.0)."""
    import dataclasses

    window = next(w for w in load_windows() if w.class_ == "chromium")
    return dataclasses.replace(
        window, geometry=Geometry(-1500, 60, 1000, 800), monitor=DP2.id
    )


def _windows_with_the_chromium_window_on_dp2():
    """The captured list, with chromium moved to DP-2 and nothing duplicated."""
    moved = _second_monitor_window()
    return [moved if w.address == moved.address else w for w in load_windows()]


def test_desktop_bounding_box_spans_both_monitors():
    desktop = Desktop((DP2, DP1))
    box = desktop.bounding_box()
    assert box.as_grim() == "-1920,0 4320x1350"


def test_scale_comes_from_the_monitor_showing_the_window():
    desktop = Desktop((DP2, DP1))
    on_dp1 = next(w for w in load_windows() if w.class_ == "herdr-app")
    assert desktop.scale_for(on_dp1) == 1.6
    assert desktop.scale_for(_second_monitor_window()) == 1.0


def test_an_unknown_monitor_falls_back_to_the_focused_one():
    import dataclasses

    desktop = Desktop((DP2, DP1))
    orphan = dataclasses.replace(
        next(w for w in load_windows() if w.class_ == "herdr-app"), monitor=99
    )
    # DP2 is not focused in this tuple, DP1 is, so an orphan is treated as DP1's.
    assert desktop.scale_for(orphan) == DP1.scale
    assert desktop.focused().name == "DP-1"


def test_no_monitors_is_a_missing_capability_not_a_crash():
    from agentcu.errors import MissingCapability

    with pytest.raises(MissingCapability):
        Desktop(()).bounding_box()


def test_shot_on_the_second_monitor_uses_that_monitors_scale(desktop):
    """A window on the 1.0 output must not be captured with the 1.6 factor."""
    desktop["hypr"]._monitors = [DP2, DP1]
    desktop["hypr"].replace(_windows_with_the_chromium_window_on_dp2())
    shot = desktop["session"].shot(
        window="class:chromium", out=Path("/tmp/agent-cu-tests/dp2.png")
    )
    assert shot.scale == 1.0
    assert shot.pixels == (1000, 800)
    # A click derived from the middle pixel of that PNG lands on the window's centre.
    x, y = shot.to_desktop(shot.pixels[0] / 2, shot.pixels[1] / 2)
    assert abs(x - (-1500 + 500)) <= 1 and abs(y - (60 + 400)) <= 1
    # ... and the PNG pixel size equals the pixel mapping of the geometry (round trip).
    assert shot.to_pixels(x, y) == (shot.pixels[0] // 2, shot.pixels[1] // 2)


def test_workspace_switch_keeps_the_address_and_the_geometry(desktop):
    """Focusing a window that lives on another workspace follows it there.

    Hyprland's `hl.dsp.focus` follows the window to its workspace; the address must not
    change and `windows()` must keep reporting the same rectangle.
    """
    herdr = next(w for w in load_windows() if w.class_ == "herdr-app")
    before = {(w.address, w.geometry.as_grim()) for w in desktop["session"].windows()}
    desktop["session"].focus("class:herdr-app")
    after = {(w.address, w.geometry.as_grim()) for w in desktop["session"].windows()}
    assert desktop["hypr"].focus_calls == [herdr.address]
    assert before == after


def test_monitors_survive_a_hypr_restart_shape(desktop):
    """`desktop()` is recomputed per call, so a monitor list that changes is picked up."""
    assert desktop["session"].hypr.desktop().scale_for(None) == 1.6
    desktop["hypr"]._monitors = [Monitor(name="DP-3", id=3, geometry=Geometry(0, 0, 2048, 1152), scale=1.25, focused=True)]
    assert desktop["session"].hypr.desktop().scale_for(None) == 1.25
    assert desktop["session"].hypr.desktop_geometry() == (0, 0, 2048, 1152)


def test_fake_hypr_defaults_to_this_workstation():
    """Guard: the default fake must keep matching the captured real output."""
    hypr = FakeHypr()
    assert [m.name for m in hypr.monitors()] == ["DP-1"]
    assert hypr.monitors()[0].id == 1
    assert hypr.scale_for(None) == 1.6


def test_from_hypr_divides_the_physical_size_by_the_scale():
    """The captured monitor JSON is physical; the domain value must be logical (ADR 0006).

    Regression: `Monitor.from_hypr` copied `width`/`height` verbatim, so the driver thought
    the desktop was 3840x2160 logical when it is 2400x1350. That made `cu shot` (desktop)
    capture 4x the screen area and produced negative clamp arithmetic for windows on the
    right/bottom edges.
    """
    import json

    from tests.fixtures import hyprland

    captured = json.loads(hyprland.MONITORS_JSON)[0]
    monitor = Monitor.from_hypr(captured)
    assert captured["width"] == 3840 and captured["scale"] == 1.6  # what Hyprland says
    assert monitor.geometry.as_grim() == "0,0 2400x1350"  # what the driver must use
    assert captured["width"] / captured["scale"] == monitor.geometry.width


def test_a_scale_one_monitor_keeps_its_size():
    monitor = Monitor.from_hypr({"name": "HDMI-1", "id": 2, "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0})
    assert monitor.geometry.as_grim() == "0,0 1920x1080"


def test_a_scale_two_monitor_halves_its_size():
    monitor = Monitor.from_hypr({"name": "eDP-1", "id": 3, "x": 0, "y": 0, "width": 2560, "height": 1440, "scale": 2.0})
    assert monitor.geometry.as_grim() == "0,0 1280x720"
