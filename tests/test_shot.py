"""Screenshots: geometry, scale, and the pixel-to-desktop mapping a caller needs."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentcu.errors import UsageError


def test_shot_of_a_window_uses_the_window_geometry(desktop):
    shot = desktop["session"].shot(window="class:herdr-app", out=Path("/tmp/agent-cu-tests/w.png"))
    assert shot.geometry.as_grim() == "312,287 1296x958"
    assert shot.window == "0x556e2d6a4100"


def test_shot_carries_the_monitor_scale_and_pixel_size(desktop):
    shot = desktop["session"].shot(window="class:herdr-app", out=Path("/tmp/agent-cu-tests/w.png"))
    assert shot.scale == 1.6
    # the real shot on this 1.6 monitor: 1296x958 logical -> 2073x1532 pixels (grim
    # floors), not the 2074x1533 that round() would predict
    assert shot.pixels == (2073, 1532)
    assert shot.geometry.contains(*shot.to_desktop(shot.pixels[0] // 2, shot.pixels[1] // 2))


def test_pixel_coordinate_maps_back_into_the_window(desktop):
    shot = desktop["session"].shot(window="class:herdr-app", out=Path("/tmp/agent-cu-tests/w.png"))
    # a click on the middle pixel of the PNG lands on the centre of the window
    px, py = shot.pixels[0] / 2, shot.pixels[1] / 2
    x, y = shot.to_desktop(px, py)
    assert shot.geometry.contains(x, y)
    assert abs(x - (312 + 1296 // 2)) <= 1
    assert abs(y - (287 + 958 // 2)) <= 1


def test_scale_can_be_overridden(desktop):
    shot = desktop["session"].shot(
        window="class:herdr-app", out=Path("/tmp/agent-cu-tests/w2.png"), scale=1.0
    )
    assert shot.scale == 1.0
    assert shot.pixels == (1296, 958)
    assert desktop["screen"].calls[-1][2] == 1.0


def test_desktop_shot_covers_every_monitor(desktop):
    shot = desktop["session"].shot(out=Path("/tmp/agent-cu-tests/d.png"))
    assert shot.geometry.as_grim() == "0,0 2400x1350"
    assert shot.window is None


def test_explicit_geometry_is_parsed(desktop):
    shot = desktop["session"].shot(geometry="100,200 300x400", out=Path("/tmp/agent-cu-tests/g.png"))
    assert shot.geometry.as_grim() == "100,200 300x400"


def test_bad_geometry_is_a_usage_error(desktop):
    with pytest.raises(UsageError):
        desktop["session"].shot(geometry="nonsense", out=Path("/tmp/agent-cu-tests/g.png"))


def test_default_output_path_is_a_png_under_scratch(desktop):
    shot = desktop["session"].shot(window="class:chromium")
    assert shot.path.suffix == ".png"
    assert str(shot.path).startswith("/tmp/agent-cu-tests")
