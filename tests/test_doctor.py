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
