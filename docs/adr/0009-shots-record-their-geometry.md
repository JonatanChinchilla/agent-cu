# ADR 0009 — A shot records the geometry its pixels describe

- Status: accepted, 2026-12-10.
- Context: an agent reads a PNG, picks a pixel, and clicks. Between the capture and the
  click the window may have moved, shrunk, changed monitor (and scale), or disappeared.
  Mapping the pixel with the *live* scale alone turns that into a silent click 400 px away
  from the button the agent saw. A PNG by itself carries no origin.

## Decision

`cu shot` writes `<png>.json` beside every image with the geometry, scale, pixel size and
window address it was captured for (`--no-sidecar` opts out). `cu click --shot PNG --pixel
X,Y` uses that sidecar, re-resolves the point against the current window and monitor, and
raises `StaleTarget` with both the old and new rectangles when something changed.
`cu click --point X,Y [window]` applies the same live check to a user-supplied point. On a
fully stale point, no click is sent.

## Why

The driver refuses to guess which window an orphan PNG belonged to: `shot_origin` gives a
named `UsageError` pointing at `cu shot --json` instead. A stale point is an ordinary part
of an agent loop (a window moves while a model thinks), so it needs a specific failure
that says "take a fresh shot" rather than a generic pointer error.

## Consequences

- Every shot leaves a small JSON file; callers wanting only an image can opt out.
- `ResolvedPoint` reports where the point came from (`pixels`, `point`, `window-relative`),
  its window, monitor and live geometry, so a JSON answer is auditable.
- The check is against the *owner monitor's* scale (ADR 0005), not a global scale, so a
  window moved to another output is detected as stale rather than silently remapped.
- `Shot.to_desktop` is still available for callers that already hold a fresh `Shot`;
  this ADR governs paths where only a path and a pixel survive.
