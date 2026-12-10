"""Integration tests: these touch the real desktop and are skipped unless asked for.

    CU_INTEGRATION=1 uv run --with pytest --python 3.13 python -m pytest -m integration
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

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
