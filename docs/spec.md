# Spec — `agent-cu`: one computer-use driver for every agent on this machine

## Problem Statement

An AI agent working on this Omarchy/Hyprland box cannot see the screen and cannot touch
it. Every candidate path is blocked: the Orca runtime is absent, `xdotool` speaks only
X11 and there is no XWayland client on screen, and Hyprland's portal exports no
`RemoteDesktop` interface. So each agent (pi, Codex, Claude Code, OpenCode, Herdr
panes) either gives up on GUI work or hand-rolls a fragile one-off recipe — and those
recipes get it wrong in the same three ways: they address windows by a loose string and
click into the wrong one, they confuse grim's scaled pixel space with Hyprland's logical
coordinate space, and they assume an accessibility tree that only GTK apps populate.

## Solution

One documented Python package and CLI, `cu`, installed once for the whole machine at
`~/Projects/agent-cu`, that composes the primitives verified to work here —
`hyprctl`, `grim`, `wtype`, `/dev/uinput` — behind a single `Session` object with a
small verb set. Ambiguity is an error, never a guess. Scaled screenshots carry their
scale so callers can map image coordinates back. Capability loss is announced by
`cu doctor` and by per-command messages that name the missing capability. A companion
Omarchy bar plugin shows the driver's health at a glance.

## User Stories

1. As an AI agent, I want to list on-screen windows with their address, class, title and
   geometry, so that I can decide which window to work on without a screenshot.
2. As an AI agent, I want to focus a window by address, class or title, so that
   keystrokes land in the window I mean.
3. As an AI agent, I want a typed screenshot of one window, so that I can reason about
   its pixels without capturing the user's whole desktop.
4. As an AI agent, I want a screenshot of the whole desktop when no window is named, so
   that I can find a window that Hyprland reports but I cannot identify.
5. As an AI agent, I want every screenshot to report the monitor scale alongside its
   geometry, so that I can convert an image coordinate into the coordinate `cu click`
   accepts.
6. As an AI agent, I want an ambiguous window query to fail with the candidate list, so
   that I never click into the wrong window silently.
7. As an AI agent, I want to read the accessibility tree of a window, so that I can act
   on stable element paths instead of pixel coordinates when the app supports it.
8. As an AI agent, I want to click an element by its tree path, so that clicks survive
   window moves and theme changes.
9. As an AI agent, I want to click a coordinate inside a window, so that I can operate
   apps that expose no tree (Electron, Qt, terminals).
10. As an AI agent, I want coordinate clicks to be expressed relative to a window, so
    that I do not have to add the window offset myself.
11. As an AI agent, I want pointer motion to actually land where I asked, so that a click
    is not lost to libinput acceleration.
12. As an AI agent, I want a stuck pointer to raise after a bounded number of attempts,
    so that I fail fast instead of clicking somewhere random.
13. As an AI agent, I want to type literal text into the focused window, so that I can
    fill a field or run a command line.
14. As an AI agent, I want to send named keys and chords, so that I can submit, cancel,
    and tab around a dialog.
15. As an AI agent, I want to type then submit in one call, so that I do not race the
    compositor between two process launches.
16. As an AI agent, I want OCR text of a window when it has no accessibility tree, so
    that I can still find a button's label before clicking it.
17. As an AI agent, I want `cu doctor` to tell me which capabilities are ok, degraded or
    missing, so that I can skip work that cannot succeed and report the gap accurately.
18. As an AI agent, I want a missing capability to produce a message naming it, so that I
    can tell my user what to install instead of guessing.
19. As an AI agent, I want stable JSON on every command, so that I can parse results
    without scraping prose.
20. As an AI agent, I want exit codes that distinguish usage errors from runtime
    failures, so that I know whether to retry or to change my call.
21. As a human user, I want the driver installed once for the whole machine and
    documented, so that every agent on this box uses the same working recipe.
22. As a human user, I want a bar widget showing whether computer use is healthy right
    now, so that I can tell an agent "the driver is down" without running commands.
23. As a human user, I want a skill file other agents can read, so that a fresh agent
    discovers the driver's verbs and constraints without me explaining them.
24. As a maintainer, I want the pure logic (queries, geometry, pointer loop) tested
    without a desktop, so that the suite runs in CI and on any machine.
25. As a maintainer, I want the desktop adapters isolated behind ports, so that a new
    backend (portal, OCR engine, tree provider) plugs in without touching the verbs.

## Implementation Decisions

- **Package layout**: `src/agentcu/` holds `model` (Window, Geometry, Query), `ports`
  (protocols for the four backends), `hypr`, `shot`, `keyboard`, `pointer`, `tree`,
  `session`, `doctor`, `cli`. One module per concern; `session` is the only place that
  composes adapters.
- **Seams**: the highest seam is `Session` — tests drive it with a fake desktop.
  Beneath it, `Query.resolve` and `Pointer.move_to` are pure functions over ports.
  No test reaches into `hyprctl` parsing through `Session`; the parser has its own tests
  against captured JSON fixtures.
- **Pointer loop**: closed-loop control over `hyprctl cursorpos` with a proportional
  clamp of 100 logical pixels per step, tolerance 2 px, budget 40 attempts. Raises
  `PointerError` when the budget is spent.
- **Query precedence**: `address:` exact → `class:` regex → `title:` regex → bare
  substring on title → bare substring on class. Multiple matches at the winning level
  raise `AmbiguousQuery` with candidates.
- **Geometry**: logical layout coordinates throughout. `Shot` carries `scale` so the
  pixel space of the PNG is recoverable; `cu shot --scale` overrides the probed value.
  A monitor's logical rectangle is its device size divided by its scale (ADR 0006), and
  `Desktop` is the one authority on that scale (ADR 0005). A window is clamped to the
  monitor owning it before `grim` sees it; a zero-area window or one off every output
  raises a `UsageError` naming it.
- **Pointer lifetime**: the `uinput` device is opened per pointer call and closed in a
  `finally`; pointer calls are serialised by a reentrant thread lock wrapped around a
  cross-process `flock` on `$XDG_STATE_HOME/agent-cu/pointer.lock` (ADR 0002, amendment).
  The wait is `--pointer-timeout` (30 s default) and its expiry raises `PointerBusy`,
  naming the holder, rather than running a second closed loop. `PointerError` carries
  `target` and `reached` as fields, and a target outside the monitor bounding box is
  refused up front instead of consuming the budget.
- **PNG validation**: a Shot's pixel size is read only after the chunk stream checks out —
  signature, a complete IHDR, and the terminating IEND. A signature-plus-24-bytes truncated
  file is rejected as truncated, never accepted as an image.
- **Focus**: `hl.dispatch(hl.dsp.focus({window = "address:0x..."}))` through `hyprctl repl`,
  because `hyprctl dispatch focuswindow` is broken on Hyprland 0.57.2. The REPL also
  accepts `hl.dsp.event("focuswindow address:...")` but that prints a Dispatcher and does
  not move focus — see ADR 0001.
- **Keyboard**: `wtype` for text, `wtype -k <Key>` for named keys, `-M/-m` for chords.
  Multiline text is split into per-line `wtype` calls separated by `Return`.
- **Tree**: AT-SPI through `python-gi`, walked to a depth limit, each element identified
  by its index path. Element actions preferred over coordinates; extents are reported
  but marked untrusted when zero.
- **Doctor**: each capability probed cheaply and reported with evidence; `tree` and `ocr`
  are `degraded` when present but partial, never `ok` unless the probe is conclusive.
- **CLI**: `argparse`, one subcommand per verb, `--json` everywhere, exit 0/1/2.
- **Plugin**: `plugin/` is an Omarchy bar widget (`dev_ia.agent-cu`) whose manifest
  declares `kinds: ["bar-widget"]`, reading `cu doctor --json` on a timer.

## Testing Decisions

- Test **behavior at the `Session` seam**, not internals: "focusing by an ambiguous
  title lists candidates" rather than "`_match_level` returns 3".
- External truth is the captured Hyprland JSON in `tests/fixtures/`, not a reimplementation
  of the parsing rule; expected values are literal, e.g. the window at
  `0x556e2d5faa10` resolves from `title:^CU probe$`.
- The pointer loop is tested with a fake cursor that applies a *non-linear* gain
  (`moved = round(delta * 0.5) + 1`) so a naive one-shot implementation fails the test.
- Geometry mapping is tested with scale 1.6 — the real value of this monitor — asserting
  `pixels == floor(logical * 1.6)`, and with a second monitor at scale 1.0 to prove the
  scale comes from the monitor owning the window.
- Integration tests are marked `@pytest.mark.integration` and skipped unless
  `CU_INTEGRATION=1`; they may take a real shot, list real windows, move the pointer and
  type into a GTK probe window (`tests/probes/gtk_probe.py`), which records what arrived
  through its own `changed` handlers. A test that needs a second monitor skips itself.
- No test may assume this workstation's size: an edge test moves its own window past the
  corner of the monitor that shows it, and a message assertion accepts whatever output
  rectangles are attached (laptop audit, finding 6).
- Resolution independence is pinned in `tests/test_resolution.py`: the pointer budget for
  six desks from 1366x768 to 7680x2160, a rotated panel's logical size, the hole of an
  L-shaped layout, a stale screenshot pixel, and an OCR upscale factor.

## Out of Scope

- X11 and other compositors.
- The `RemoteDesktop` portal and libei backends (documented as future adapters).
- `ydotool`/`dotool` daemons and anything requiring root.
- Video capture, audio, and clipboard manipulation.