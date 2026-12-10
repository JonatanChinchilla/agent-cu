# ADR 0007 — Reachability is per output, not per bounding box

- Status: accepted, 2026-12-10.
- Context: the laptop-resolution review asked what happens with a laptop at 1366x768
  beside a 1920x1080 monitor above it. Hyprland allows overlapping and offset outputs,
  so their bounding box can contain pixels that belong to no output at all.

## Decision

`Desktop.on_an_output(x, y)` is the reachability test used by `Session._check_reachable`
before `click`/`move`. `Desktop.bounding_box()` remains useful for whole-desktop captures
and for naming the layout in an error, but it never decides whether a point is reachable.
`Desktop.holes()` reports the dead rectangles for tests and diagnostics.

## Why

In the L-shaped example the bounding box is `-1920,0 3286x1080`, yet the point `200,900`
is on neither screen. The old check accepted it: the closed loop spent its whole attempt
budget and then reported "cursor stuck ... input may be grabbed by the focused window".
There was no grabbed window; the target simply could not exist. Refusing it before the
loop, naming every output, tells the caller to pick a point on a real monitor.

## Consequences

- A layout with a hole gets a fast `UsageError` (exit 2) for points in the hole.
- A point on any output is still reached by the same closed loop (ADR 0002).
- `holes()` is a row-strip subtraction of the output rectangles from the bounding box;
  it is diagnostic, not an extra authority that could disagree with `monitor_at`.
  **Amendment (2026-12-10, Codex third pass):** to keep them from disagreeing at all,
  `Geometry.contains` is half-open (`x <= px < x + width`, likewise for y), so a point on
  a monitor's right or bottom edge — the first line of the neighbouring position — is
  outside that output instead of being both on it and inside a reported hole.
- Multi-output pointer travel crosses a hole only if the caller asks for it; the driver
  does not route around dead space.
