"""The doctor report shape and the renderings a caller parses."""

from __future__ import annotations

import json

from agentcu.doctor import probe
from agentcu.model import Doctor


def test_probe_covers_every_capability_name(desktop):
    report = probe(desktop["session"])
    names = {row["capability"] for row in report.rows}
    assert {
        "windows",
        "focus",
        "shot",
        "scale",
        "keyboard",
        "pointer",
        "tree",
        "ocr",
    } <= names


def test_rows_are_plain_dicts_so_cli_json_round_trips(desktop):
    report = probe(desktop["session"])
    payload = json.loads(report.to_json())
    assert payload["healthy"] is True
    assert all(isinstance(row, dict) for row in payload["capabilities"])
    assert all(row["state"] != "maybe" for row in payload["capabilities"])


def test_text_marks_ok_degraded_and_missing(desktop):
    report = Doctor()
    report.add("windows", Doctor.OK, "fine")
    report.add("tree", Doctor.DEGRADED, "gtk only", fix="use shot + read")
    report.add("ocr", Doctor.MISSING, "no tesseract", fix="install tesseract")
    text = report.to_text()
    assert text.startswith("ok   windows")
    assert "deg  tree" in text
    assert "MISS ocr" in text
    assert "fix: install tesseract" in text
    assert report.healthy is False


def test_healthy_ignores_degraded(desktop):
    report = Doctor()
    report.add("windows", Doctor.OK, "fine")
    report.add("tree", Doctor.DEGRADED, "gtk only")
    assert report.healthy is True


def test_pointer_probe_can_be_skipped(desktop):
    report = probe(desktop["session"], pointer_probe=False)
    pointer = next(row for row in report.rows if row["capability"] == "pointer")
    assert pointer["state"] == Doctor.DEGRADED
    assert "skipped" in pointer["evidence"]


# --- the libatspi abort ---------------------------------------------------
#
# libatspi calls g_error() when it cannot reach the accessibility bus; g_error()
# calls abort(), which no Python except clause can catch. So `AtspiTree.available`
# must never reach get_desktop() on a host whose bus is unreachable. Regression
# for the crash observed on 2026-12-10 (`cu doctor` exited 134 / SIGABRT).


class _ExplodingAtspi:
    def get_desktop(self, _index):  # pragma: no cover - must never be called
        raise AssertionError("get_desktop() must not be reached on a dead bus")


def test_tree_available_skips_libatspi_when_bus_is_unreachable(monkeypatch):
    from agentcu import tree as tree_mod

    monkeypatch.setattr(tree_mod, "bus_reachable", lambda: (False, "no bus here"))
    adapter = tree_mod.AtspiTree()
    monkeypatch.setattr(
        tree_mod.AtspiTree, "atspi", property(lambda self: _ExplodingAtspi())
    )
    ok, evidence = adapter.available()
    assert ok is False
    assert "no bus here" in evidence


def test_tree_available_uses_the_bus_when_it_is_reachable(monkeypatch):
    from agentcu import tree as tree_mod

    class _Desktop:
        def get_child_count(self):
            return 3

    class _Atspi:
        def get_desktop(self, _index):
            return _Desktop()

    monkeypatch.setattr(tree_mod, "bus_reachable", lambda: (True, "org.a11y.Bus is present"))
    adapter = tree_mod.AtspiTree()
    monkeypatch.setattr(tree_mod.AtspiTree, "atspi", property(lambda self: _Atspi()))
    ok, evidence = adapter.available()
    assert ok is True
    assert "3 application(s)" in evidence


def test_bus_reachable_reports_false_without_any_bus_evidence(monkeypatch, tmp_path):
    from agentcu import tree as tree_mod

    for name in ("AT_SPI_BUS_ADDRESS", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tree_mod, "_session_bus_path", lambda: None)
    ok, why = tree_mod.bus_reachable()
    assert ok is False
    assert "libatspi would abort" in why


def test_bus_reachable_trusts_an_explicit_at_spi_address(monkeypatch):
    from agentcu import tree as tree_mod

    monkeypatch.setenv("AT_SPI_BUS_ADDRESS", "unix:path=/run/user/1000/at-spi/bus_0")
    monkeypatch.setattr(tree_mod, "_session_bus_path", lambda: None)
    ok, why = tree_mod.bus_reachable()
    assert ok is True
    assert "AT_SPI_BUS_ADDRESS" in why
