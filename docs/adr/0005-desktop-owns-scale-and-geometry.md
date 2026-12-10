# 0005 — One `Desktop` value is the authority on scale and monitor geometry

- **Status**: Accepted (2026-12-10)
- **Supersedes**: nothing; extends 0001

## Context

Scale and monitor geometry were reached through `Hyprland.scale_for(window)` and
`Hyprland.desktop_geometry()`, two methods that each re-ran `hyprctl monitors -j` and each
decided for itself what "the monitor that shows this window" means. `shot`, `read` and the
pointer loop all consulted one or the other, so a window on a second output had two
possible answers and nothing was the single place to look.

Issue #1 asks which scale wins when a window spans monitors with different scales. The
honest answer cannot come from scattered call sites.

## Decision

Introduce `agentcu.model.Desktop`, a frozen value holding `tuple[Monitor, ...]`, and make
`Monitors.desktop()` the port method that returns it. Everything that needs a scale or a
monitor rectangle asks the `Desktop`:

- `Desktop.owner(window)` — the monitor whose `id` matches the window, else the focused one.
- `Desktop.scale_for(window)` — that owner's scale; `1.0` when there is no monitor at all.
- `Desktop.region_for(window)` — that owner's logical rectangle, for clamping captures.
- `Desktop.bounding_box()` — the union of every monitor, for a whole-desktop shot.

`Hyprland.scale_for` and `desktop_geometry` stay as thin wrappers so existing callers keep
working, but they now delegate.

The rule for a window that spans monitors: the scale of the monitor that **owns** it
(`window.monitor` from `hyprctl clients -j`) wins, not an average and not the largest.
Hyprland assigns exactly one monitor to a toplevel, so there is no spanning window in the
layout model. A window whose monitor id is unknown falls back to the focused monitor.

The consequence for a capture is deliberate and worth stating: `Session._capture` clamps a
named window's rectangle to its owner monitor (`Geometry.clamp`). If a Window's rectangle
ever did cross an output boundary, the part on the other output is cropped out of the
Shot — the Shot is "this window as seen on the monitor that owns it". A Window reported
outside its own monitor rectangle is treated as a stale layout and refused with
"outside every output" rather than captured from the wrong screen. A future
multi-output capture would need a different policy (one Shot per output, stitched), and
`tests/test_capture_edges.py` pins today's behaviour.

## Consequences

- One place to test and one place to change; `FakeHypr` can present a second monitor by
  handing over a different `Desktop` (see `tests/test_monitors.py`).
- `Desktop` is recomputed on every call — a hotplug or an `hyprctl` restart is picked up
  with no cached state.
- The `Monitors` port gained a method, so any other backend must implement `desktop()`.
