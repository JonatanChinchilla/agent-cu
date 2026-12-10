# ADR 0009 — A shot records the geometry its pixels describe

- Status: accepted, 2026-12-10.
- Context: an agent reads a PNG, picks a pixel, and clicks. Between the capture and the
  click the window may have moved, shrunk, changed monitor (and scale), or disappeared.
  Mapping the pixel with the *live* scale alone turns that into a silent click 400 px away
  from the button the agent saw. A PNG by itself carries no origin.

## Decision

`cu shot` writes `<png>.json` beside every image with the geometry, scale, pixel size,
window address and (when a window was clamped to its monitor) the window's own rectangle
it was captured for. `--no-sidecar` opts out and removes any older sidecar at that path,
so a new PNG is never paired with old metadata. `cu click --shot PNG --pixel X,Y` parses
that sidecar as a `ShotRecord` and maps the pixel through the **recorded** geometry and
scale — never today's, so `--scale`, a rotated output or a rescale since the capture still
maps correctly. It then re-resolves against the current window and monitors and raises
`StaleTarget` when the window moved, its address differs, the PNG on disk is not the one
recorded, or the recorded geometry × scale disagrees with the image.
`cu click --point X,Y [window]` applies the same live check to a user-supplied point. On a
fully stale point, no click is sent.

## Why

The driver refuses to guess which window an orphan PNG belonged to: `shot_record` raises a
named `UsageError` telling the caller to re-take the shot, instead of inferring a rectangle
from the live desktop (a missing, unreadable or incomplete sidecar is never guessed). A stale point is an ordinary part
of an agent loop (a window moves while a model thinks), so it needs a specific failure
that says "take a fresh shot" rather than a generic pointer error.

## Consequences

- Every shot leaves a small JSON file; callers wanting only an image can opt out.
- `ResolvedPoint` reports where the point came from (`pixels`, `point`, `window-relative`),
  its window, monitor and live geometry, so a JSON answer is auditable.
- A desktop point is checked against the *owner monitor's* scale (ADR 0005); a pixel from
  a shot uses the scale recorded with it. A window moved to another output is detected as
  stale rather than silently remapped.
- `source_geometry` is written only when a clamp actually happened, so an edge-clamped
  window's fresh shot is not mistaken for a stale one.
- `Shot.to_desktop` is still available for callers that already hold a fresh `Shot`;
  this ADR governs paths where only a path and a pixel survive.

## Amendment (2026-12-10, Codex third pass)

The first implementation wrote `scale` and `window` into the sidecar but read back only
the geometry, and compared that rectangle with the live window rectangle — always a
mismatch for a window clamped to its monitor, so a *fresh* shot of an edge window was
reported stale. Both are fixed. Related: `Geometry.contains` is now half-open, so a point
on a monitor's right/bottom edge is outside the output instead of being both on it and in
a reported hole.
