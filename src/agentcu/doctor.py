"""`cu doctor`: one row per capability, each with the evidence that decided it."""

from __future__ import annotations

from pathlib import Path

from .model import Doctor


def probe(session, *, pointer_probe: bool = True) -> Doctor:
    """Build the health report. Cheap, read-only, never clicks."""
    report = Doctor()

    # windows + focus come from the same adapter
    ok, evidence = session.hypr.available()
    report.add("windows", Doctor.OK if ok else Doctor.MISSING, evidence,
               fix="" if ok else "install hyprland (hyprctl)")
    if ok:
        try:
            windows = session.windows()
            active = session.active()
            detail = f"{len(windows)} mapped window(s)"
            detail += f"; active: {active.class_}" if active else "; no active window"
            report.add("focus", Doctor.OK, detail)
        except Exception as exc:  # noqa: BLE001 - any failure is the verdict
            report.add("focus", Doctor.MISSING, str(exc),
                       fix="hyprctl repl must answer hl.dispatch(hl.dsp.focus(...))")
    else:
        report.add("focus", Doctor.MISSING, "hyprctl unavailable")

    # shot
    ok, evidence = session.screen.available()
    report.add("shot", Doctor.OK if ok else Doctor.MISSING, evidence,
               fix="" if ok else "install grim")
    if ok:
        try:
            monitors = list(session.hypr.monitors())
            scales = ", ".join(f"{m.name}@{m.scale:g}" for m in monitors) or "no monitors"
            report.add("scale", Doctor.OK, scales)
        except Exception as exc:  # noqa: BLE001
            report.add("scale", Doctor.DEGRADED, str(exc))

    # keyboard
    ok, evidence = session.keyboard.available()
    report.add("keyboard", Doctor.OK if ok else Doctor.MISSING, evidence,
               fix="" if ok else "install wtype")

    # pointer
    if pointer_probe:
        ok, evidence = _pointer_evidence(session)
        report.add("pointer", Doctor.OK if ok else Doctor.MISSING, evidence,
                   fix="" if ok else "allow the user write access to /dev/uinput")
    else:
        report.add("pointer", Doctor.DEGRADED, "probe skipped (--no-pointer)")

    # tree
    ok, evidence = session.tree.available()
    if ok:
        report.add("tree", Doctor.DEGRADED, evidence,
                   fix="Electron, Qt and terminals publish no tree; use shot + read")
    else:
        report.add("tree", Doctor.MISSING, evidence, fix="install at-spi2-core")

    # ocr
    ok, evidence = session.reader.available()
    report.add("ocr", Doctor.OK if ok else Doctor.MISSING, evidence,
               fix="" if ok else "install tesseract")

    return report


def _pointer_evidence(session) -> tuple[bool, str]:
    cursor = getattr(session, "_cursor", None)
    if cursor is not None and hasattr(cursor, "available"):
        return cursor.available()
    from .uinput import UInputCursor

    return UInputCursor(session.hypr).available()


def capabilities(report: Doctor) -> dict[str, str]:
    return {row["capability"]: row["state"] for row in report.rows}


__all__ = ["Path", "capabilities", "probe"]
