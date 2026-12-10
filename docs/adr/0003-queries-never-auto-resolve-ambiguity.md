# ADR 0003 — Substring queries never auto-resolve ambiguity

Date: 2026-12-10
Status: accepted

## Context

Agents address windows with human strings ("the chromium window"). Hyprland reports
several windows whose class or title contain the same substring, and an agent's next
action is usually destructive (a click, a keystroke, a screenshot of someone's private
window).

## Decision

`Query.resolve(windows)` follows a fixed precedence: exact `address:`, then `class:`,
then `title:` (each a case-insensitive regex on the respective field), then a bare
substring against title, then against class. If more than one window matches at the
winning level, resolution raises `AmbiguousQuery` listing `address`, `class` and `title`
for each candidate. `active` resolves to the focused window. There is no "first match".

## Consequences

- An agent that guesses a loose query gets a candidate list it can copy an address from,
  not a silent click into the wrong window.
- Deterministic tests: the resolver is a pure function over a list of windows.
- Slightly chattier first use per window; worth it against misfires.