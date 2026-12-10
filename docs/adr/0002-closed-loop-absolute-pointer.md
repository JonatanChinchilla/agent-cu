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
## Amendment (2026-12-10, issue #4)

**Device lifetime.** The `uinput` device is opened at the start of a pointer call and
closed in a `finally` at its end (`Session.close_pointer`, called from `click` and `move`).
A partial move that raises `PointerError` still tears the device down, so repeated calls do
not accumulate `agent-cu-pointer` devices in `hyprctl devices`. One call = one open, no
matter how many closed-loop steps it takes. Verified live: six device names before and
after `cu move`, zero `agent-cu` devices left after three calls.

**Concurrent calls are serialised — across processes too.** A process-wide reentrant lock
(`Session._POINTER_LOCK`) alone would only serialise threads inside one interpreter, so it
is wrapped around a real `flock(2)` on `<scratch>/pointer.lock` (`agentcu.locking.pointer_lock`).
Two `cu` processes now take the pointer in turn: the `flock` is held for one whole closed
loop, so a second process waits (up to 30 s) instead of reading a cursor its rival is
moving. If the lock cannot be taken in time the call still proceeds — refusing to click
because another process is busy would be worse than a degraded loop, whose tolerance and
budget already handle a contended cursor. The `RLock` makes the same-thing-twice case
(threads sharing one `Session`) reentrant; `flock` alone is *not* reentrant, because it is
held per open file description.

**Failure text.** `PointerError` carries `target` and `reached` as fields in addition to the
message, so a caller can decide whether to retry, widen the tolerance, or report where the
pointer is stuck. `cu click --json` prints the same `cu: cursor stuck at ... ` line on
stderr with exit 1, never a traceback.

**Targets that cannot be reached are refused, not chased.** A point outside the monitor
bounding box raises `UsageError` (`Session._check_reachable`) before the loop starts. The
loop cannot land on it, so the alternative is a full attempt budget spent and a
`PointerError` about a stuck cursor — misleading, because nothing is grabbing the pointer.
