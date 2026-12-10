# ADR 0002 — Closed-loop absolute pointer over relative `uinput`

Date: 2026-12-10
Status: accepted

## Context

Wayland gives no absolute pointer injection to a client without the RemoteDesktop
portal. `/dev/uinput` can emit `EV_REL`/`EV_KEY`, but libinput applies pointer
acceleration, so `REL_X dx` moves an unpredictable number of logical pixels — and the
mapping differs per device profile.

## Decision

`Pointer.move_to` is a control loop: it reads `hyprctl cursorpos`, writes a clamped,
proportional relative delta, and repeats until the cursor is within `tolerance` logical
pixels or it exhausts `max_attempts`. A single move uses at most 100 logical pixels of
delta per step so acceleration stays in its linear region.

## Consequences

- Convergence is deterministic and testable with a fake cursorpos backend: the loop is
  pure logic over a `Cursor` port, so TDD covers it without a desktop.
- A stuck cursor (window grabbed it, compositor ignored input) surfaces as an explicit
  `PointerError` after the budget, instead of a silent no-op followed by a wrong click.
- Cost: 2–10 `hyprctl` calls per click. Acceptable; `hyprctl` is a Unix socket call.
- Absolute targeting via portal or `wlrctl` remains a future plug-in at the same seam.