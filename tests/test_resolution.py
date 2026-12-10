"""Resolution independence: the six findings of the laptop audit (ADR 0007..0009).

Every test here is a failure the driver had on a desktop other than this workstation:
a 4K panel at scale 1.0, a rotated panel, an L-shaped two-output layout, a stale
screenshot, unreadable small text, and a real desktop smaller than the one the old
integration tests assumed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import fake_png

from agentcu.errors import PointerError, StaleTarget, UsageError
from agentcu.model import Desktop, Geometry, Monitor, Window, logical_size
from agentcu.pointer import Pointer
from agentcu.session import Session

# --- finding 1: the pointer budget must scale with the desktop --------------


class _Gain:
    """A cursor whose motion is a fixed fraction of what was asked, like libinput."""

    def __init__(self, gain: float = 0.5) -> None:
        self.x, self.y = 0, 0
        self.gain = gain

    def position(self):
        return (self.x, self.y)

    def move_relative(self, dx, dy):
        self.x += int(dx * self.gain) or (1 if dx else 0)
        self.y += int(dy * self.gain) or (1 if dy else 0)

    def click(self, button="left"):
        pass


@pytest.mark.parametrize(
    "width,height",
    [(1366, 768), (1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160), (7680, 2160)],
)
def test_the_pointer_reaches_the_far_corner_of_any_resolution(width, height):
    """A fixed 40-attempt budget capped at 100 px/step could not cross a 4K desktop."""
    pointer = Pointer(cursor=_Gain())
    landed = pointer.move_to(width - 1, height - 1)
    assert abs(landed[0] - (width - 1)) <= 2
    assert abs(landed[1] - (height - 1)) <= 2


def test_the_budget_grows_with_the_distance_and_keeps_a_floor():
    pointer = Pointer(cursor=_Gain())
    assert pointer.budget_for(0) == 40  # the floor leaves room to recover an overshoot
    assert pointer.budget_for(500) >= 40
    assert pointer.budget_for(3800) > pointer.budget_for(500)
    # worst useful step is step_cap * min_gain = 2 px, so the budget must cover that
    assert pointer.budget_for(3800) >= 3800 / 2


def test_an_explicit_budget_still_pins_the_loop_for_tests():
    pointer = Pointer(cursor=_Gain(gain=0.001))
    pointer.max_attempts = 5
    with pytest.raises(PointerError) as caught:
        pointer.move_to(900, 900)
    assert "after 5 attempts" in str(caught.value)
    assert caught.value.attempts == 5


def test_exhausting_the_budget_says_how_many_attempts_were_spent():
    pointer = Pointer(cursor=_Gain(gain=0.001))
    pointer.max_attempts = 3
    pointer.tolerance = 0.0
    with pytest.raises(PointerError) as caught:
        pointer.move_to(2000, 2000)
    message = str(caught.value)
    assert "2000,2000" in message
    assert "after 3 attempts" in message


# --- finding 2: a rotated monitor is not the size of its unrotated self ----


def test_a_rotated_monitor_swaps_its_logical_size():
    """Hyprland divides the *transformed* pixel size by the scale (Monitor.cpp)."""
    assert logical_size(1920, 1080, 1.0) == (1920, 1080)
    assert logical_size(1920, 1080, 2.0) == (960, 540)
    assert logical_size(1920, 1080, 1.0, transform=1) == (1080, 1920)
    assert logical_size(1920, 1080, 1.5, transform=3) == (720, 1280)
    # even transforms do not rotate
    assert logical_size(1920, 1080, 1.0, transform=2) == (1920, 1080)


def test_monitor_from_hypr_honours_transform():
    data = {
        "id": 0, "name": "HDMI-A-1",
        "x": 0, "y": 0, "width": 3840, "height": 2160,
        "scale": 1.6, "transform": 1, "focused": True,
    }
    monitor = Monitor.from_hypr(data)
    assert monitor.geometry.size == (1350, 2400)
    assert monitor.transform == 1
    assert monitor.to_dict()["transform"] == 1


def test_a_portrait_desktop_puts_its_holes_beside_the_monitor():
    portrait = Monitor(
        name="HDMI-A-1", id=0, geometry=Geometry(0, 0, 1080, 1920), scale=1.0, transform=1,
    )
    desktop = Desktop((portrait,))
    assert desktop.bounding_box() == Geometry(0, 0, 1080, 1920)
    assert desktop.on_an_output(1079, 1919)
    assert desktop.holes() == []


# --- finding 3: the pointer can only reach pixels that exist ----------------


LAPTOP = Monitor(name="eDP-1", id=0, geometry=Geometry(0, 0, 1366, 768), scale=1.0, focused=True)
EXTERNAL = Monitor(name="HDMI-A-1", id=1, geometry=Geometry(-1920, 0, 1920, 1080), scale=1.0)


def test_a_hole_inside_the_bounding_box_is_not_a_reachable_point():
    """An L-shaped layout: (0,1000) is inside the bounding box but on no output.

    Before the fix `_check_reachable` used `bounding_box()`, so this point passed the
    check, the loop spent its entire budget, and the caller was told its input was grabbed.
    """
    desktop = Desktop((LAPTOP, EXTERNAL))
    assert desktop.bounding_box().contains(200, 900)
    assert not desktop.on_an_output(200, 900)


def test_holes_reports_the_dead_space_of_an_l_shape():
    desktop = Desktop((LAPTOP, EXTERNAL))
    holes = desktop.holes()
    assert holes, "an L-shaped layout has dead space inside its bounding box"
    box = desktop.bounding_box()
    assert box == Geometry(-1920, 0, 3286, 1080)
    # the hole is right of the external monitor (x>0) and below the laptop (y>768)
    assert any(h.contains(200, 900) for h in holes)


def test_a_stacked_layout_has_no_holes():
    top = Monitor(name="a", id=0, geometry=Geometry(0, 0, 1920, 1080), scale=1.0)
    bottom = Monitor(name="b", id=1, geometry=Geometry(0, 1080, 1920, 1080), scale=1.0)
    assert Desktop((top, bottom)).holes() == []


def test_clicking_a_hole_is_refused_before_the_loop():
    """An L-shaped layout has points inside its bounding box that are on no output."""
    session = _session_on(Desktop((LAPTOP, EXTERNAL)))
    with pytest.raises(UsageError) as caught:
        session.click_point(200, 900)  # inside the bounding box, on no output
    message = str(caught.value)
    assert "outside" in message and "cannot reach" in message
    assert "-1920,0 1920x1080" in message, "every output must be named"


# --- findings 4 and 5: a point from a shot means what the shot said ---------


def _session_on(desktop: Desktop, windows: list[Window] | None = None) -> Session:
    """A real Session over the shared fakes, but with an arbitrary monitor layout."""
    from tests.conftest import FakeCursor, FakeHypr, FakeKeyboard, FakeReader, FakeScreen, FakeTree

    hypr = FakeHypr(windows=windows, monitors=list(desktop.monitors))
    return Session(
        hypr=hypr,
        screen=FakeScreen(),
        keyboard=FakeKeyboard(),
        tree=FakeTree(),
        reader=FakeReader(),
        cursor=FakeCursor(hypr),
        scratch=Path("/tmp/agent-cu-tests"),
    )


def _one_window_session() -> tuple[Session, Window]:
    window = Window.from_hypr({
        "address": "0xabc123", "class": "editor", "title": "notes",
        "at": [312, 287], "size": [1296, 958], "workspace": {"id": 1},
        "monitor": 1, "xwayland": False, "mapped": True,
    })
    return _session_on(Desktop((DP1,)), [window]), window


DP1 = Monitor(name="DP-1", id=1, geometry=Geometry(0, 0, 2400, 1350), scale=1.6, focused=True)


def test_a_shot_writes_the_geometry_beside_it():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/sidecar.png")
    shot = session.shot(window=window.address, out=out)
    sidecar = out.with_suffix(".png.json")
    assert sidecar.exists(), "a shot without its geometry cannot be re-resolved later"
    payload = json.loads(sidecar.read_text())
    assert payload["geometry"] == shot.geometry.to_dict()
    assert payload["window"] == window.address
    assert payload["scale"] == pytest.approx(1.6)


def test_no_sidecar_leaves_no_json():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/bare.png")
    session.shot(window=window.address, out=out, sidecar=False)
    assert not out.with_suffix(".png.json").exists()


def test_a_pixel_resolves_through_the_recorded_geometry_and_scale():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/resolve.png")
    session.shot(window=window.address, out=out)
    resolved = session.resolve_point(shot=out, window=window.address, pixel=(160, 96))
    # 160/1.6 = 100, 96/1.6 = 60, added to the recorded origin
    assert (resolved.x, resolved.y) == (412, 347)
    assert resolved.monitor == "DP-1"
    assert resolved.source == "pixels"


def test_a_pixel_from_a_moved_window_is_stale_not_silent():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/stale.png")
    session.shot(window=window.address, out=out)
    moved = Window.from_hypr({
        "address": "0xabc123", "class": "editor", "title": "notes",
        "at": [700, 287], "size": [1296, 958], "workspace": {"id": 1},
        "monitor": 1, "xwayland": False, "mapped": True,
    })
    session.hypr.replace([moved])
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, window=window.address, pixel=(160, 96))
    message = str(caught.value)
    assert "312,287 1296x958" in message
    assert "700,287 1296x958" in message
    assert "fresh `cu shot`" in message


def test_a_pixel_outside_the_window_now_is_stale():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/far.png")
    session.shot(window=window.address, out=out)
    # crop the window smaller after the shot: the same pixel is now outside it
    smaller = Window.from_hypr({
        "address": "0xabc123", "class": "editor", "title": "notes",
        "at": [312, 287], "size": [200, 100], "workspace": {"id": 1},
        "monitor": 1, "xwayland": False, "mapped": True,
    })
    session.hypr.replace([smaller])
    with pytest.raises(StaleTarget):
        session.resolve_point(shot=out, window=window.address, pixel=(160, 96))


def test_a_point_outside_its_window_is_stale():
    session, window = _one_window_session()
    with pytest.raises(StaleTarget):
        session.resolve_point(window=window.address, point=(50, 50))


def test_a_point_inside_its_window_resolves():
    session, window = _one_window_session()
    resolved = session.resolve_point(window=window.address, point=(400, 400))
    assert (resolved.x, resolved.y) == (400, 400)
    assert resolved.window == "0xabc123"
    assert resolved.source == "point"


def test_a_window_relative_point_that_left_the_window_is_a_usage_error():
    session, window = _one_window_session()
    with pytest.raises(UsageError):
        session.resolve_point(window=window.address, at=(9000, 9000))


def test_exactly_one_way_of_saying_where():
    session, window = _one_window_session()
    with pytest.raises(UsageError):
        session.resolve_point(window=window.address)
    with pytest.raises(UsageError):
        session.resolve_point(window=window.address, point=(1, 1), at=(1, 1))


def test_a_pixel_needs_its_shot():
    session, window = _one_window_session()
    with pytest.raises(UsageError):
        session.resolve_point(window=window.address, pixel=(1, 1))
    with pytest.raises(UsageError):
        session.resolve_point(shot=Path("/tmp/agent-cu-tests/none.png"))


def test_a_missing_sidecar_says_what_to_do():
    session, window = _one_window_session()
    orphan = Path("/tmp/agent-cu-tests/orphan.png")
    orphan.write_bytes(fake_png(4, 4))
    with pytest.raises(UsageError) as caught:
        session.resolve_point(shot=orphan, window=window.address, pixel=(1, 1))
    assert "cu shot" in str(caught.value) and "sidecar" in str(caught.value)


# --- finding 5: small text needs more pixels than the panel gives -----------


def test_read_upscales_the_capture_when_asked():
    session, window = _one_window_session()
    result = session.read(window=window.address, upscale=2.0)
    _geometry, _path, scale = session.screen.calls[-1]
    assert scale == pytest.approx(3.2), "the monitor scale times the upscale factor"
    assert result["upscale"] == 2.0


def test_read_without_upscale_uses_the_monitor_scale():
    session, window = _one_window_session()
    result = session.read(window=window.address)
    _geometry, _path, scale = session.screen.calls[-1]
    assert scale == pytest.approx(1.6)
    assert "upscale" not in result


# --- finding 6: no test may assume this workstation's size ------------------


def test_the_budgeted_pointer_works_on_a_small_laptop_desktop():
    """The old integration test moved a window to 2000,1000; a 1366x768 laptop has not."""
    session = _session_on(Desktop((LAPTOP,)))
    landed = session.move(1360, 760)  # refused only if off the layout, never for size
    assert abs(landed[0] - 1360) <= 2 and abs(landed[1] - 760) <= 2


# --- Codex third pass on 4622662: six findings -----------------------------


def test_the_monitor_edge_pixel_is_outside_the_output():
    """`Geometry` is half-open: `x + width` is the first pixel of the next position.

    Inclusive bounds made `monitor_at(0, 768)` answer LAPTOP while `holes()` also reported
    that point as a hole, so a point on a monitor's right/bottom edge both passed and failed
    the reachability check depending on which one was asked.
    """
    desktop = Desktop((LAPTOP, EXTERNAL))
    assert desktop.on_an_output(0, 767)
    assert not desktop.on_an_output(0, 768), "the bottom edge is out of the output"
    assert not desktop.on_an_output(1366, 100), "the right edge is out of the output"
    assert desktop.on_an_output(1365, 767)
    for monitor in desktop.monitors:
        edge_x = monitor.geometry.x + monitor.geometry.width
        edge_y = monitor.geometry.y + monitor.geometry.height
        assert desktop.monitor_at(edge_x, monitor.geometry.y) is not monitor
        assert desktop.monitor_at(monitor.geometry.x, edge_y) is not monitor


def test_a_point_on_the_desktop_edge_is_refused():
    session = _session_on(Desktop((LAPTOP,)))
    with pytest.raises(UsageError):
        session.click_point(1366, 100)


def test_a_pixel_maps_through_the_scale_recorded_in_the_sidecar():
    """A shot taken with `--scale 2` must map its pixels at 2, not at today's 1.6."""
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/scaled.png")
    session.shot(window=window.address, out=out, scale=2.0)
    resolved = session.resolve_point(shot=out, window=window.address, pixel=(160, 96))
    # 312 + 160/2 = 392, 287 + 96/2 = 335 -- the recorded scale, not 1.6's 412,347
    assert (resolved.x, resolved.y) == (392, 335)


def test_a_sidecar_that_disagrees_with_its_png_is_stale():
    """Rewrite the recorded scale: the image is 2073x1532 px, scale 1.0 would say 1296x958."""
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/rescaled.png")
    session.shot(window=window.address, out=out)
    payload = json.loads(out.with_suffix(".png.json").read_text())
    payload["scale"] = 1.0
    out.with_suffix(".png.json").write_text(json.dumps(payload))
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, window=window.address, pixel=(160, 96))
    assert "the sidecar and the image disagree" in str(caught.value)


def test_a_sidecar_for_another_window_is_stale():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/other.png")
    session.shot(window=window.address, out=out)
    payload = json.loads(out.with_suffix(".png.json").read_text())
    payload["window"] = "0xdeadbeef"
    out.with_suffix(".png.json").write_text(json.dumps(payload))
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, window=window.address, pixel=(160, 96))
    assert "0xdeadbeef" in str(caught.value)


def test_a_replaced_png_is_stale_against_its_sidecar():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/replaced.png")
    session.shot(window=window.address, out=out)
    out.write_bytes(fake_png(8, 8))  # a different image under the same name
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, window=window.address, pixel=(4, 4))
    assert "the file was replaced" in str(caught.value)


def test_an_edge_clamped_shot_resolves_against_its_own_window():
    """A window wider than its monitor is clamped for the capture; a fresh shot must not
    then be called stale because the recorded rectangle is smaller than the live one."""
    wide = Window.from_hypr({
        "address": "0x556e2d6a4100", "class": "wide", "title": "wide",
        "at": [-40, 200], "size": [1296, 958], "workspace": {"id": 1},
        "monitor": 1, "xwayland": False, "mapped": True,
    })
    session = _session_on(Desktop((DP1,)), [wide])
    out = Path("/tmp/agent-cu-tests/clamped.png")
    shot = session.shot(window="wide", out=out)
    assert shot.geometry.x == 0, "the capture is clamped to the monitor"
    assert shot.source_geometry is not None and shot.source_geometry.x == -40
    resolved = session.resolve_point(shot=out, window="wide", pixel=(160, 96))
    # clamped origin is 0,200: 0 + 160/1.6 = 100, 200 + 96/1.6 = 260
    assert (resolved.x, resolved.y) == (100, 260)


def test_a_no_sidecar_shot_removes_metadata_from_an_older_image():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/reused.png")
    session.shot(window=window.address, out=out)
    assert out.with_suffix(".png.json").exists()
    session.shot(window=window.address, out=out, sidecar=False)
    assert not out.with_suffix(".png.json").exists(), "an old sidecar must not pair with a new PNG"


# --- Codex fourth pass: no query must not bypass the sidecar ----------------


def test_a_shot_without_a_query_still_validates_its_owner():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/no-query.png")
    session.shot(window=window.address, out=out)
    moved = Window.from_hypr({
        "address": window.address, "class": "editor", "title": "notes",
        "at": [700, 287], "size": [1296, 958], "workspace": {"id": 1},
        "monitor": 1, "xwayland": False, "mapped": True,
    })
    session.hypr.replace([moved])
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, pixel=(160, 96))
    assert "312,287 1296x958" in str(caught.value)
    assert "700,287 1296x958" in str(caught.value)


def test_a_pixel_outside_the_png_is_stale_even_without_a_query():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/outside-png.png")
    shot = session.shot(window=window.address, out=out)
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, pixel=(shot.pixels[0] + 10, 96))
    assert "outside" in str(caught.value) and str(shot.pixels[0]) in str(caught.value)


def test_a_shot_whose_owner_has_gone_is_stale():
    session, window = _one_window_session()
    out = Path("/tmp/agent-cu-tests/gone-owner.png")
    session.shot(window=window.address, out=out)
    session.hypr.replace([])
    with pytest.raises(StaleTarget) as caught:
        session.resolve_point(shot=out, pixel=(160, 96))
    assert window.address in str(caught.value)
