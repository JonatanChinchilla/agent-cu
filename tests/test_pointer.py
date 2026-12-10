"""Clicking: the closed pointer loop, coordinate frames, and element actions."""

from __future__ import annotations

import pytest

from agentcu.errors import PointerError, UsageError


def test_click_at_a_window_relative_point_lands_there(desktop):
    result = desktop["session"].click("class:herdr-app", at=(100, 50))
    assert result["mode"] == "point"
    assert result["at"] == [412, 337]
    x, y = desktop["cursor"].position()
    assert abs(x - 412) <= 2 and abs(y - 337) <= 2


def test_click_focuses_the_window_first(desktop):
    desktop["session"].click("class:herdr-app", at=(10, 10))
    assert desktop["hypr"].focus_calls == ["0x556e2d6a4100"]
    assert desktop["cursor"].clicks == ["left"]


def test_no_focus_skips_the_focus_call(desktop):
    desktop["session"].click("class:herdr-app", at=(10, 10), focus_first=False)
    assert desktop["hypr"].focus_calls == []


def test_click_without_a_point_aims_at_the_centre(desktop):
    result = desktop["session"].click("class:herdr-app")
    assert result["at"] == [312 + 1296 // 2, 287 + 958 // 2]


def test_absolute_click_ignores_the_window_offset(desktop):
    result = desktop["session"].click("class:herdr-app", at=(900, 700), relative=False)
    assert result["at"] == [900, 700]


def test_right_button_is_forwarded(desktop):
    desktop["session"].click("class:herdr-app", at=(10, 10), button="right")
    assert desktop["cursor"].clicks == ["right"]


def test_relative_point_outside_the_window_is_a_usage_error(desktop):
    with pytest.raises(UsageError):
        desktop["session"].click("class:herdr-app", at=(5000, 5000))


def test_pointer_loop_makes_several_smaller_steps_not_one_big_one(desktop):
    desktop["session"].click("class:herdr-app", at=(600, 400))
    # the non-linear fake cannot be crossed in a single move
    assert len(desktop["cursor"].moves) >= 3


def test_pointer_converges_from_a_far_corner(desktop):
    desktop["hypr"].set_cursor(0, 0)
    landed = desktop["session"].move(1500, 900)
    assert abs(landed[0] - 1500) <= 2
    assert abs(landed[1] - 900) <= 2


def test_stuck_cursor_raises_pointer_error(desktop):
    class Stuck:
        speed = 1.0

        def position(self):
            return (10, 10)

        def move_relative(self, dx, dy):
            return None

        def click(self, button="left"):
            return None

    pointer = desktop["session"]._pointer_for()
    pointer.cursor = Stuck()
    pointer.max_attempts = 5
    with pytest.raises(PointerError):
        pointer.move_to(900, 900)


def test_click_on_an_element_path_invokes_the_element_action(desktop):
    result = desktop["session"].click("class:herdr-app", element="0/0")
    assert result["mode"] == "element"
    assert desktop["tree"].invocations == [("0x556e2d6a4100", "0/0", None)]
    assert desktop["cursor"].clicks == []


# --- a failed click must not leave the button held -------------------------
#
# Regression for the Codex QA finding of 2026-12-10: `UInputCursor.click` sent
# button-down, slept, then sent button-up with no `finally`, so an interrupt in
# that window left the virtual button pressed until teardown.


class _RecordingDevice:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def write(self, kind, code, value):
        self.events.append((kind, code, value))

    def syn(self):
        self.events.append(("syn",))


def test_click_releases_the_button_even_if_the_sleep_is_interrupted(monkeypatch):
    from agentcu import uinput as uinput_mod

    cursor = uinput_mod.UInputCursor(hypr=None)
    device = _RecordingDevice()
    ecodes = uinput_mod._evdev()[1]
    monkeypatch.setattr(cursor, "_require", lambda: (device, ecodes))

    real_sleep = uinput_mod.time.sleep

    def interrupted(_seconds):
        raise KeyboardInterrupt("the user pressed Ctrl-C mid-click")

    monkeypatch.setattr(uinput_mod.time, "sleep", interrupted)
    with pytest.raises(KeyboardInterrupt):
        cursor.click("left")

    values = [value for kind, _code, value in (e for e in device.events if e[0] != "syn")]
    assert values == [1, 0], "button-down must be followed by button-up despite the interrupt"
