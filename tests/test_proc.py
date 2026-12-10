"""`proc`: the seam every adapter runs external tools through.

Codex QA (2026-12-10) found `CommandError` was produced at `src/agentcu/proc.py`
but no test ever asserted its three messages (timeout, non-zero exit, bad JSON).
"""

from __future__ import annotations

import sys

import pytest

from agentcu.errors import MissingCapability
from agentcu.proc import CommandError, run, run_json


def test_a_missing_executable_is_a_missing_capability():
    with pytest.raises(MissingCapability) as caught:
        run(["agent-cu-no-such-binary-xyz"], capability="windows")
    assert caught.value.capability == "windows"


def test_a_non_zero_exit_carries_the_stderr():
    with pytest.raises(CommandError) as caught:
        run([sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"],
            capability="shot")
    message = str(caught.value)
    assert "exited 3" in message
    assert "boom" in message
    assert caught.value.capability == "shot"


def test_a_timeout_is_a_command_error_naming_the_seconds():
    with pytest.raises(CommandError) as caught:
        run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2, capability="pointer")
    assert "timed out after" in str(caught.value)


def test_run_json_rejects_malformed_output():
    with pytest.raises(CommandError) as caught:
        run_json([sys.executable, "-c", "print('{not json')"], capability="windows")
    assert "did not return JSON" in str(caught.value)


def test_run_json_accepts_valid_output_and_empty_output():
    assert run_json([sys.executable, "-c", "print('{\"a\": 1}')"]) == {"a": 1}
    assert run_json([sys.executable, "-c", "pass"]) is None


def test_a_successful_run_returns_stdout_without_a_trailing_newline():
    out = run([sys.executable, "-c", "print('hello')"])
    assert out == b"hello\n"
