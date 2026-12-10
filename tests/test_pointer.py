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


# --- the pointer device is opened and closed per call, and leaks nothing (issue #4) ---
#
# ADR 0002 accepts closed-loop control and accepted `PointerError` on budget exhaustion,
# but nothing asserted the uinput device does not accumulate across calls, or that the
# failure text says enough for a caller to decide whether to retry.


def test_each_click_opens_and_closes_exactly_one_device(desktop):
    cursor = desktop["cursor"]
    for _ in range(5):
        desktop["session"].click("class:herdr-app", at=(10, 10))
    assert cursor.created == 5
    assert cursor.destroyed == 5
    assert cursor.open_count == 0, "the uinput device leaked across calls"


def test_move_and_click_share_the_one_device_within_a_call(desktop):
    cursor = desktop["cursor"]
    desktop["session"].click("class:herdr-app", at=(50, 50))
    # one click = one open, no matter how many closed-loop steps it took
    assert cursor.created == 1
    assert cursor.destroyed == 1
    assert len(cursor.moves) >= 3


def test_budget_exhaustion_names_both_the_target_and_where_it_got_stuck(desktop):
    pointer = desktop["session"]._pointer_for()
    pointer.max_attempts = 3
    pointer.tolerance = 0.0

    class OnePixelPerStep:
        speed = 1.0

        def __init__(self):
            self.x, self.y = 0, 0

        def position(self):
            return (self.x, self.y)

        def move_relative(self, dx, dy):
            self.x += 1
            self.y += 1

        def click(self, button="left"):
            pass

    pointer.cursor = OnePixelPerStep()
    with pytest.raises(PointerError) as caught:
        pointer.move_to(900, 900)
    message = str(caught.value)
    assert "900,900" in message, "the target must be in the message"
    assert "3,3" in message, "the achieved point must be in the message"
    assert caught.value.capability == "pointer"


def test_pointer_error_carries_the_two_points_as_fields():
    error = PointerError((120.4, 88.6), (7.0, 9.0))
    assert error.target == (120.4, 88.6)
    assert error.reached == (7.0, 9.0)


def test_a_failed_move_is_a_json_error_object_not_a_traceback(monkeypatch, capsys):
    """`cu click --json` must fail in the same shape it succeeds in."""
    import json as json_mod

    from agentcu import cli
    from agentcu.errors import PointerError as PE

    class _Session:
        def click(self, *args, **kwargs):
            raise PE((500, 500), (10, 10))

    monkeypatch.setattr(cli, "_session", lambda args: _Session())
    code = cli.main(["click", "herdr-app", "--at", "10,10", "--json"])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "cursor stuck at 10,10 while moving to 500,500" in captured.err
    assert "Traceback" not in captured.err
