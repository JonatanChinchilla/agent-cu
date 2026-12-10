# ADR 0008 — The pointer's attempt budget scales with distance

- Status: accepted, 2026-12-10.
- Context: the closed loop in ADR 0002 used `max_attempts = 40` and `step_cap = 100`,
  a hard travel limit of roughly 4000 px. On a 4K laptop at scale 1.0 a far-corner click
  stopped at `3829,2159`; on a dual-4K desk it stopped at `4000,2159`. Both failures were
  reported as a possibly grabbed input, sending the caller to look for a window that did
  not exist. The workstation happens to be 2400x1350 logical at scale 1.6, which is why
  nobody saw it here.

## Decision

`Pointer.budget_for(distance)` derives the budget from the initial distance:

```
max(40, int((distance - tolerance) / max(step_cap * min_gain, min_gain)) + 10)
```

The loop exits early as soon as the point is reached, so a short move is not slowed by a
large allowance. `max_attempts` is now `int | None`: when set (tests, callers that want a
hard bound) it pins the budget instead. `PointerError` carries `.attempts` and includes
the number in its message.

## Why

The step shrinks by half whenever it overshoots, down to `step_cap * min_gain` (2 px by
default). Budgeting for that worst-case step is the cheapest policy that cannot confuse a
long distance with a stuck cursor. The 10 extra attempts leave room to recover from an
overshoot without inflating the normal path.

## Consequences

- A 7680x2160 logical desktop is reached in a few dozen iterations, not 40.
- A genuinely stuck cursor still fails, but now says how many attempts it spent.
- An explicit `max_attempts` keeps the old fail-fast behaviour for tests and special
  callers.
- The budget is computed once at the start of a move, from the current cursor position.
