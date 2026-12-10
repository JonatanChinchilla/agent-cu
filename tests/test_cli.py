"""The CLI surface: exit codes and the JSON/text split a caller parses.

Codex QA (2026-12-10) noted stories 19 and 20 — stable JSON on every verb and exit
codes that separate usage errors from runtime failures — were implemented but not
covered by a test. These drive `main()` directly with a fake Session so no desktop
is touched.
"""

from __future__ import annotations

import json
import types

import pytest

from agentcu import cli
from agentcu.errors import MissingCapability, WindowNotFound


@pytest.fixture
def stub(monkeypatch):
    """Replace Session.local with a scripted Session and capture stdout/stderr."""
    calls: dict[str, object] = {}

    class _Session:
        def type_text(self, text, *, window=None, submit=False, submit_key="Return"):
            calls["type"] = (text, window, submit, submit_key)
            return {"typed": len(text), "window": window, "keys": [submit_key] if submit else []}

        def move(self, x, y):
            calls["move"] = (x, y)
            return (int(x), int(y))

        def windows(self):
            raise WindowNotFound("no window matches 'nope'")

        def focus(self, query):
            raise MissingCapability("hyprctl is not installed", capability="windows")

    monkeypatch.setattr(cli, "_session", lambda args: _Session())
    return types.SimpleNamespace(calls=calls)


def test_type_submit_reaches_the_session(stub, capsys):
    code = cli.main(["type", "SELECT 1", "--window", "herdr-app", "--submit"])
    assert code == 0
    assert stub.calls["type"] == ("SELECT 1", "herdr-app", True, "Return")
    assert "submitted with Return" in capsys.readouterr().out


def test_type_json_is_stable(stub, capsys):
    code = cli.main(["type", "hi", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["typed"] == 2
    assert payload["keys"] == []


def test_move_json_reports_the_landed_point(stub, capsys):
    code = cli.main(["move", "12", "34", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["landed"] == [12, 34]


def test_a_missing_window_is_exit_1(stub):
    assert cli.main(["windows"]) == 1


def test_a_missing_capability_is_exit_1_and_names_the_capability(stub, capsys):
    code = cli.main(["focus", "herdr-app"])
    assert code == 1
    assert "capability: windows" in capsys.readouterr().err


def test_a_malformed_point_is_a_usage_error_exit_2():
    assert cli.main(["click", "herdr-app", "--at", "1,2,3"]) == 2
    assert cli.main(["click", "herdr-app", "--at", "nonsense"]) == 2
