"""Run a command and give back its bytes, or raise with the command in the message."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

from .errors import MissingCapability


class CommandError(MissingCapability):
    """A backend command failed; the message carries its exit code and stderr."""


def have(binary: str) -> bool:
    return shutil.which(binary) is not None


def run(
    argv: list[str],
    *,
    input_bytes: bytes | None = None,
    timeout: float = 20.0,
    capability: str | None = None,
) -> bytes:
    """Run `argv` to completion, returning stdout. Raises `CommandError` on failure."""
    executable = argv[0]
    if not have(executable):
        raise MissingCapability(
            f"{executable} is not installed", capability=capability or executable
        )
    try:
        proc = subprocess.run(
            argv,
            input=input_bytes,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CommandError(
            f"{' '.join(argv)} timed out after {timeout:.0f}s", capability=capability
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode(errors="replace").strip() or "no stderr"
        raise CommandError(
            f"{' '.join(argv)} exited {proc.returncode}: {detail}",
            capability=capability,
        )
    return proc.stdout


def run_text(argv: list[str], **kwargs: Any) -> str:
    return run(argv, **kwargs).decode(errors="replace")


def run_json(argv: list[str], **kwargs: Any) -> Any:
    raw = run_text(argv, **kwargs).strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CommandError(
            f"{argv[0]} did not return JSON: {exc}", capability=kwargs.get("capability")
        ) from exc
