# 0006 — Hyprland monitor width/height are physical; the layout is logical

- **Status**: Accepted (2026-12-10)
- **Fixed by**: this ADR

## Context

`shot`, `read` and the whole-desktop capture ask Hyprland for the desktop rectangle and
hand it to `grim -g`. That rectangle came from `Monitor.from_hypr`, which copied the
`width` and `height` fields of `hyprctl monitors -j` verbatim. On this workstation they are
**3840x2160** — and every other coordinate the driver touches is not:

- `hyprctl clients -j` reports a window's `at`/`size` in logical pixels. `cliamp` at
  `415,172 1169x1084` sits inside a 2400x1350 desktop, not inside 3840x2160.
- `hyprctl cursorpos` is logical: the pointer physically clamps at **2399,1350**.
- `grim -g "0,0 2400x1350"` returns exactly 3840x2160 pixels at scale 1.6 — one screen.
  `grim -g "0,0 3840x2160"` returns 6144x3456, i.e. 2.56 screens of which most is black.

So the desktop really is **2400x1350 logical** at scale 1.6, and the driver was describing
it as 3840x2160. Two failures followed, both reproduced live before this ADR:

1. `cu shot` (no window, no `-g`) captured `0,0 3840x2160` — 4x the pixels, mostly empty —
   and every pixel-to-desktop mapping derived from it was wrong.
2. A window at the right or bottom edge, e.g. the real `3600,1900 1100x760`, was clamped
   with `min(3600+1100, 3840)`, giving a phantom `240x260` region that touched no output;
   grim failed with *"supplied geometry did not intersect with any outputs"*. With the
   true 2400x1350 the same window clamps to `0..2400 x 0..1350`, which grim captures.

The `x`/`y` fields are already logical (they are layout positions), so only the size
fields need the conversion. The original code was written when `grim -g` was assumed to
take physical pixels; the `-s` flag is what bridges the two frames.

## Decision

`Monitor.from_hypr` divides `width`/`height` by `scale` and rounds to the nearest logical
pixel:

```python
scale = float(data.get("scale", 1.0) or 1.0)
width = round(int(data["width"]) / scale)
height = round(int(data["height"]) / scale)
```

Rounding, not flooring: 3840/1.6 is exactly 2400 and 2160/1.6 exactly 1350, and a
half-logical-pixel display is better described by the nearest integer. A monitor at scale
1.0 (the common second output) is unchanged. A guard keeps the factor at 1.0 when the
reported scale is zero or missing.

## Consequences

- `cu shot` with no arguments now captures one screen: `geometry 0,0 2400x1350`,
  `pixels 3840x2160`.
- Windows on the right/bottom edge clamp to a region grim can render, or fail with a
  message naming the window and its rectangle — never a phantom 240x260 region.
- `Monitor.geometry` is logical everywhere, consistent with `Window.geometry`,
  `cursorpos` and `Shot.to_desktop`.
- The rule is pinned by `tests/test_monitors.py::test_from_hypr_divides_the_physical_size_by_the_scale`
  against the captured `hyprctl monitors -j` output in `tests/fixtures/hyprland.py`.
