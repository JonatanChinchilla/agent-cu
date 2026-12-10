# ADR 0004 — Check the accessibility bus in pure Python before libatspi

Date: 2026-12-10
Status: accepted

## Context

`cu doctor` exited **134 with a core dump** when run without `DBUS_SESSION_BUS_ADDRESS`
and `XDG_RUNTIME_DIR` (a sandboxed shell, a systemd unit, a fresh `env -i`). The message
was:

```
(process:197335): atspi-ERROR **: 14:56:43.230: AT-SPI: Couldn't connect to accessibility bus. Is at-spi-bus-launcher running?
```

That is not an exception. libatspi calls `g_error()` when it cannot reach the bus, and
`g_error()` calls `abort()`. It fires inside `Atspi.get_desktop(0)`, *before* Python's
`try/except` around the call can see anything, so the `except Exception` in
`AtspiTree.available()` is unreachable code on that path. `cu doctor` is the command every
caller is told to run first, and it was the one command that could kill the process.

The same shape of failure exists wherever a C library reports a fatal error through
`g_error()`: the boundary must be checked *before* the library is entered.

## Decision

`src/agentcu/tree.py` exports `bus_reachable() -> (bool, str)`, a pure-Python probe, and
`AtspiTree.available()` calls it before it touches `gi`. The probe accepts, in order:

1. `AT_SPI_BUS_ADDRESS` set — a caller has named the bus; trust it.
2. `org.a11y.Bus` present on the session bus. That is one hand-marshalled `Hello` and one
   `NameHasOwner` over a `socket.AF_UNIX` connection to the socket named by
   `DBUS_SESSION_BUS_ADDRESS` (or `$XDG_RUNTIME_DIR/bus`). No dependency, no GLib.
3. An `at-spi` socket directory under `$XDG_RUNTIME_DIR` — the last witness, used when the
   session bus is not on the well-known path.

Anything else reports `tree: missing` with the reason, and the rest of `doctor` runs.

## Consequences

- `cu doctor` exits 0 and reports `tree: missing` on a busless host, where before it
  aborted. Verified: `env -u DBUS_SESSION_BUS_ADDRESS -u XDG_RUNTIME_DIR cu doctor` exits
  0 and prints the `MISS tree` row.
- The probe is deliberately optimistic at step 3: an `at-spi` socket directory that exists
  but whose bus is dead still reaches libatspi. That is the price of not re-implementing
  a11y; the abort is only guaranteed away on a host with no a11y evidence at all.
- `_bus_can_reach` talks D-Bus by hand, so the check adds ~30 lines of wire format to a
  module that otherwise has none. It is the only correct place: importing `dbus-next` or
  shelling out to `gdbus` would add a dependency or a subprocess per probe.
- Every future optional C dependency gets the same treatment: a Python-level reachability
  check in front of it, never a `try/except` around an abort-prone call.
