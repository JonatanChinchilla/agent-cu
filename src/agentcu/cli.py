"""The `cu` command line: one subcommand per verb, `--json` everywhere."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import doctor as doctor_mod
from .errors import CuError, UsageError
from .session import Session

USAGE_EXIT = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cu",
        description=(
            "Computer-use driver for this Hyprland desktop: windows, screenshots, "
            "pointer, keyboard, accessibility trees and OCR."
        ),
        epilog="Run `cu doctor` first: it reports which capabilities work right now.",
    )
    parser.add_argument("--version", action="version", version="cu 0.1.0")
    parser.add_argument(
        "--pointer-timeout",
        type=float,
        default=30.0,
        metavar="SECONDS",
        help=(
            "how long `click`/`move` wait for the machine-wide pointer lock before "
            "reporting that another process is using the pointer (default 30)"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("doctor", help="report which capabilities work here")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-pointer", action="store_true", help="skip the uinput probe")

    p = sub.add_parser("windows", help="list mapped windows")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("focus", help="focus a window by query")
    p.add_argument("query")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("shot", help="capture the desktop, a window, or a rectangle")
    p.add_argument("--window", "-w", help="window query")
    p.add_argument("--geometry", "-g", help="rectangle as 'x,y wxh'")
    p.add_argument("--out", "-o", help="output PNG path")
    p.add_argument("--scale", "-s", type=float, help="override the probed monitor scale")
    p.add_argument(
        "--no-sidecar", action="store_true",
        help="skip the <png>.json that lets a later --pixel click re-resolve its point",
    )
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("tree", help="read the accessibility tree of a window")
    p.add_argument("--window", "-w", help="window query (default: active)")
    p.add_argument("--depth", "-d", type=int, default=6)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("click", help="click an element, a point, or a window's centre")
    p.add_argument("query", nargs="?", help="window query (optional with --pixel/--point)")
    p.add_argument("--element", "-e", help="element path from `cu tree` (e.g. 0/1/2)")
    p.add_argument("--at", help="point inside the window as 'x,y'")
    p.add_argument("--absolute", action="store_true", help="treat --at as desktop coordinates")
    p.add_argument(
        "--shot", metavar="PNG",
        help="a PNG from `cu shot`; combine with --pixel to re-resolve a point from it",
    )
    p.add_argument(
        "--pixel", metavar="X,Y",
        help="a pixel in the --shot image; refused when the window has moved since (stale)",
    )
    p.add_argument("--point", metavar="X,Y", help="a desktop coordinate, checked against the window")
    p.add_argument("--scale", type=float, help="override the scale recorded for --shot")
    p.add_argument("--button", "-b", default="left", choices=["left", "right", "middle"])
    p.add_argument("--no-focus", action="store_true", help="do not focus before clicking")
    p.add_argument("--action", help="element action name (default: activate)")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("type", help="type text into the focused window (optionally submit)")
    p.add_argument("text")
    p.add_argument("--window", "-w", help="focus this window first")
    p.add_argument(
        "--submit", action="store_true",
        help="press Return after the text, in the same process (story 15)",
    )
    p.add_argument(
        "--submit-key", default="Return",
        help="the key that submits (default: Return); use with --submit",
    )
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("key", help="press named keys or chords")
    p.add_argument("keys", nargs="+", help="e.g. Return ctrl+c")
    p.add_argument("--window", "-w", help="focus this window first")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("read", help="OCR a shot of a window into text")
    p.add_argument("--window", "-w", help="window query (default: active)")
    p.add_argument("--boxes", action="store_true", help="include per-word pixel boxes")
    p.add_argument(
        "--upscale", type=float, metavar="FACTOR",
        help=(
            "capture at FACTOR x the monitor density before OCR: small text on a "
            "scale-1.0 panel reads better at 2"
        ),
    )
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("move", help="move the pointer to a desktop coordinate")
    p.add_argument("x", type=float)
    p.add_argument("y", type=float)
    p.add_argument("--json", action="store_true")

    return parser


def _parse_point(text: str) -> tuple[float, float]:
    """Parse 'x,y' strictly: exactly two numbers, no silent truncation."""
    parts = text.replace(" ", "").split(",")
    if len(parts) != 2:
        raise UsageError(f"--at must look like '120,48', not {text!r}")
    try:
        return (float(parts[0]), float(parts[1]))
    except ValueError as exc:
        raise UsageError(f"--at must look like '120,48', not {text!r}") from exc


def _click_resolved(session: Session, args: argparse.Namespace) -> tuple[Any, str]:
    """Click a point that came from an earlier shot, refusing a stale one.

    `--pixel` needs its `--shot` so the platform can re-derive the desktop point from the
    live layout; `--point` is checked against the window it claims to be in. Either way the
    failure is `StaleTarget` with the numbers that changed, not a click in the wrong place
    (ADR 0009).
    """
    if args.pixel and not args.shot:
        raise UsageError("--pixel needs the --shot it came from")
    if args.shot and not args.pixel:
        raise UsageError("--shot is only useful with --pixel")
    resolved = session.resolve_point(
        shot=Path(args.shot) if args.shot else None,
        window=args.query,
        pixel=_parse_point(args.pixel) if args.pixel else None,
        point=_parse_point(args.point) if args.point else None,
        scale=args.scale,
    )
    if resolved.window == "desktop":
        landed = session.click_point(resolved.x, resolved.y, args.button)
        result = {
            "mode": "point", "window": "desktop", "at": [resolved.x, resolved.y],
            "landed": list(landed), "button": args.button, "relative": False,
        }
    else:
        result = session.click(
            resolved.window,
            at=(resolved.x, resolved.y),
            relative=False,
            button=args.button,
            focus_first=not args.no_focus,
        )
    result["resolved"] = resolved.to_dict()
    if args.json:
        return result, ""
    return None, (
        f"clicked {args.button} at {resolved.x},{resolved.y} "
        f"({resolved.source} on {resolved.monitor})"
    )


def _session(args: argparse.Namespace) -> Session:
    return Session.local(pointer_timeout=getattr(args, "pointer_timeout", 30.0))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        session = _session(args)
        payload, text = _dispatch(session, args)
    except UsageError as exc:
        print(f"cu: {exc}", file=sys.stderr)
        return exc.exit_code
    except CuError as exc:
        hint = f"\n  capability: {exc.capability} (run `cu doctor`)" if exc.capability else ""
        print(f"cu: {exc}{hint}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:  # pragma: no cover - interactive
        return 130

    if payload is not None:
        print(json.dumps(payload, indent=2))
    elif text:
        print(text)
    return 0


def _dispatch(session: Session, args: argparse.Namespace) -> tuple[Any, str]:
    command = args.command

    if command == "doctor":
        report = doctor_mod.probe(session, pointer_probe=not args.no_pointer)
        return (report.to_dict(), "") if args.json else (None, report.to_text())

    if command == "windows":
        windows = session.windows()
        if args.json:
            return [w.to_dict() for w in windows], ""
        lines = [
            f"{w.address}  {w.class_:<24} {w.geometry.as_grim():<20} {w.title}"
            for w in windows
        ]
        return None, "\n".join(lines)

    if command == "focus":
        window = session.focus(args.query)
        return (window.to_dict(), "") if args.json else (None, f"focused {window.label}")

    if command == "shot":
        shot = session.shot(
            window=args.window,
            geometry=args.geometry,
            out=args.out,
            scale=args.scale,
            sidecar=not args.no_sidecar,
        )
        if args.json:
            return shot.to_dict(), ""
        return None, (
            f"{shot.path}\n  geometry {shot.geometry.as_grim()}  scale {shot.scale:g}  "
            f"pixels {shot.pixels[0]}x{shot.pixels[1]}"
        )

    if command == "tree":
        window, elements = session.tree_of(args.window or "active", depth=args.depth)
        if args.json:
            return {"window": window.to_dict(), "elements": [e.to_dict() for e in elements]}, ""
        lines = [f"{window.class_} — {window.title}  ({len(elements)} elements)"]
        lines += [
            f"{'  ' * e.path.count('/')}{e.path:<10} {e.role:<18} {e.name[:60]}"
            f"{'  [' + ','.join(e.actions) + ']' if e.actions else ''}"
            for e in elements
        ]
        return None, "\n".join(lines)

    if command == "click":
        if args.shot or args.pixel or args.point:
            return _click_resolved(session, args)
        at = _parse_point(args.at) if args.at else None
        result = session.click(
            args.query,
            element=args.element,
            at=at,
            button=args.button,
            focus_first=not args.no_focus,
            relative=not args.absolute,
            action=args.action,
        )
        if args.json:
            return result, ""
        if result["mode"] == "element":
            return None, f"invoked {result['action']} on element {result['element']}"
        return None, f"clicked {result['button']} at {result['at'][0]},{result['at'][1]}"

    if command == "type":
        result = session.type_text(
            args.text, window=args.window, submit=args.submit, submit_key=args.submit_key
        )
        if args.json:
            return result, ""
        detail = f"typed {result['typed']} chars"
        if result["keys"]:
            detail += f"; submitted with {' '.join(result['keys'])}"
        return None, detail

    if command == "key":
        result = session.key(args.keys, window=args.window)
        return (result, "") if args.json else (None, f"pressed {' '.join(result['keys'])}")

    if command == "read":
        result = session.read(
            window=args.window, with_boxes=args.boxes, upscale=args.upscale
        )
        if args.json:
            return result, ""
        return None, result["text"]

    if command == "move":
        landed = session.move(args.x, args.y)
        return ({"landed": list(landed)}, "") if args.json else (
            None,
            f"cursor at {landed[0]},{landed[1]}",
        )

    raise UsageError(f"unknown command {command!r}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
