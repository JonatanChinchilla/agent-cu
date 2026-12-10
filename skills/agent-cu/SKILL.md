---
name: agent-cu
description: >
  Drive this Hyprland desktop from a shell: list windows, focus one, screenshot it, click a
  point or an accessibility element, type text, press keys, and OCR a window back into text.
  Use when a task needs to see or touch a GUI window (open an app and interact with it, read
  what a window shows, reproduce a UI bug, verify that an app renders correctly, click a
  button in an app that has no CLI). The tool is `cu` and it needs no root, no daemon, and no
  X11. Triggers: computer use, drive the desktop, click in an app, screenshot a window, read
  what is on screen, automate a GUI, take over the mouse, type into an app, `cu doctor`.
---

# agent-cu — drive this desktop

`cu` is a small computer-use driver for a Hyprland/Wayland desktop. One process per call,
no server, no root. It composes the primitives that already work on this machine:

| capability | primitive | notes |
|---|---|---|
| window truth | `hyprctl clients -j` | class, title, pid, geometry, workspace |
| focus | `hyprctl repl` + `hl.dispatch(hl.dsp.focus(...))` | `hyprctl dispatch <verb>` is broken on this build |
| screenshot | `grim` | output is multiplied by the monitor scale (1.6 here); windows are clamped to their monitor |
| pointer | `/dev/uinput` via `python-evdev` | closed-loop absolute positioning; the user has write ACL, no root |
| keyboard | `wtype` | types into the focused window only |
| tree | AT-SPI (`python-gobject`) | GTK-only; Electron/Qt/terminals publish nothing |
| OCR | `tesseract` | reads a screenshot back into text |

**Always start with `cu doctor`.** It prints one row per capability with the evidence that
decided it, and a `fix:` line for anything missing. Everything below assumes the referenced
row says `ok`.

```bash
cu doctor                 # the map of what works right now
cu doctor --json          # same report, for scripts
```

Exit codes: `0` success, `1` a capability failed (the message names the capability), `2` the
caller asked for something malformed. Every subcommand takes `--json`.

## Naming a window

Every verb that touches a window takes the same *query*. Resolution has a fixed precedence
and **ambiguity never auto-resolves**:

1. `address:0x556e…` or a bare `0x556e…` — unique by construction; prefer it when you have
   run `cu windows` once and want to act several times.
2. `class:<regex>` — `class:^chromium$`
3. `title:<regex>` — `title:^Herdr$`
4. a bare substring, matched against titles first, then classes.

If two windows match at the winning level, `cu` fails and lists the candidates with their
addresses. `active` names whatever has focus.

```bash
cu windows                                  # address, class, geometry, title — one per line
cu windows --json
cu focus herdr-app
cu focus active
cu focus title:^Herdr$
cu focus 0x556e2d6a4100
```

Prefer `address:` in a multi-step task. Classes and titles change under you; the address of
a window you already resolved does not.

## Screenshots

```bash
cu shot                                  # whole desktop, every monitor
cu shot -w herdr-app                     # one window, cropped to its geometry
cu shot -g "312,287 1296x958"            # an explicit rectangle, in desktop coordinates
cu shot -w active -o /tmp/now.png        # a specific path
cu shot -w herdr-app -s 1.0              # override the monitor scale
```

The output reports `geometry`, `scale` and `pixels`. **Pixels are not desktop coordinates**:
a window at scale 1.6 comes back 1.6× wider than its logical width. To turn a pixel you
found in the PNG (say, the centre of a button) into a point `cu click` accepts:

```
desktop_x = geometry.x + pixel_x / scale
desktop_y = geometry.y + pixel_y / scale
```

`--json` gives you those fields directly, and `agentcu.model.Shot.to_desktop(px, py)` does
the arithmetic in Python.

**Geometry is logical.** A monitor's `hyprctl monitors -j` `width`/`height` are device
pixels; `cu` swaps them for a 90°/270° `transform`, then divides by the scale. On this 4K
panel at 1.6 the desktop is 2400x1350, not 3840x2160: `cu shot` with no arguments reports
`geometry 0,0 2400x1350 pixels 3840x2160`. A window hanging off an edge is clamped to its
monitor; a minimised window (zero area) or one pushed entirely off every output fails with
the window address in the message.

**Any resolution, any layout.** The pointer budget grows with the distance, so a 4K panel
at scale 1.0 or a dual-4K desk is reachable. A point inside a hole of an L-shaped layout
(inside the bounding box, on no output) is refused before the loop instead of being
reported as a grabbed input. Ignore the old "grabbed input" reading when the message says
`outside` — that is a bad coordinate, not a busy window.

## Clicking

```bash
cu click herdr-app                       # the centre of the window
cu click herdr-app --at 120,48           # a point relative to the window's top-left
cu click herdr-app --at 900,700 --absolute   # a desktop coordinate, no window offset
cu click herdr-app --button right
cu click herdr-app --no-focus            # do not focus first
cu click herdr-app --element 0/1/2       # invoke an element's action (see `cu tree`)

# a pixel you saw in an earlier screenshot: re-resolved, refused if it went stale
cu shot -w herdr-app -o /tmp/w.png --json
cu click herdr-app --shot /tmp/w.png --pixel 160,96
cu click herdr-app --point 412,347       # a desktop point, checked against the window
```

`cu shot` writes `/tmp/w.png.json` with the geometry it captured (skip it with
`--no-sidecar`). If the window moved, shrank or changed monitor in between, `--pixel` fails
with a stale-target error naming the old and new rectangles instead of clicking the wrong
spot. Never hardcode a pixel from a shot you did not just retake.

A point click is closed-loop: `cu` wakes the pointer with a uinput device, nudges it
proportionally, reads `hyprctl cursorpos`, and repeats until it lands within 2 px or gives
up with a clear error. That error usually means the focused window has grabbed the pointer
(a game or a fullscreen capture); there is nothing to fix in the driver.

An element click never moves the pointer: it calls the accessibility action, which is what
you want when the GUI exposes a tree.

## Typing and keys

```bash
cu type "import os"                      # into whatever has focus
cu type "SELECT 1" -w 0x556e…            # focus the window first, then type
cu type "SELECT 1" -w 0x556e… --submit   # type and press Return in one process
cu type "go" --submit-key ctrl+Return    # a different submit key
cu key Return
cu key ctrl+shift+c Escape Page_Down
cu key --window herdr-app ctrl+s
```

`wtype` writes into the focused window only. `cu type -w <query>` focuses first, and
multiline text is sent line by line with `Return` between lines. Use `--submit` rather
than a separate `cu key Return` whenever the text and the submit must not be split: two
separate process launches leave a gap in which the compositor can move focus.

## Reading a window

Two paths, cheapest first:

```bash
cu tree -w herdr-app            # AT-SPI: roles, names, element paths
cu tree -w herdr-app --json
cu read -w herdr-app            # screenshot + OCR into plain text
cu read -w herdr-app --boxes    # OCR with per-word pixel boxes
cu read -w herdr-app --upscale 2 # capture at 2x density first: small text reads better
cu read                         # the focused window
```

`cu tree` fails with a `capability: tree` hint when the window publishes no tree. That is
expected for Electron, Qt and terminal windows. Fall back to `cu read`, then to
`cu shot` + your own eyes on the PNG.

## Concurrency

Only one `cu` process drives the pointer at a time: a machine-wide `flock` serialises
`click` and `move` across processes, and a second caller waits up to `--pointer-timeout`
seconds (30 by default) before failing with `pointer is busy: pid N has held the pointer
lock`. Retry, or raise the timeout if the other call is legitimately slow. A `cu move x y`
target outside the monitor layout fails at once, naming the desktop rectangle, instead of
spending the attempt budget. A Shot's PNG is validated (complete chunk stream) before its
size is trusted, so a truncated capture is an error, never an image.

## What it will not do

- It does not decide anything for you. It has no notion of a task, a goal, or a "next step":
  it resolves a window, executes one verb, and reports.
- It does not work on X11 or on a session without Hyprland. `hyprctl` is the window source.
- It does not inject keyboard through uinput. That path was tried and the events were
  dropped (`wtype` is the reliable one); uinput is used only for the pointer.
- It does not run as root and does not start a daemon.

## A worked example

Focus a music player, read the track, and skip it:

```bash
cu doctor                                        # confirm the map first
cu windows                                       # find the player's address
export W=0x556e2e308d40
cu shot -w "$W" -o /tmp/player.png
cu read -w "$W"                                  # "▶ Amiga Lofi - Bjarne Oeverli"
cu click "$W" --at 640,540                       # the button, from the shot
cu read -w "$W"                                  # verify the track changed
```

## Environment

- `cu` reads `$PATH` for `hyprctl`, `grim`, `wtype`, `tesseract`, and the AT-SPI bus.
- Screenshots default to `/tmp/agent-cu/<timestamp>-<class>.png`.
- Nothing else is configurable; there is no config file and no state between calls.

## If something is missing

`cu doctor` names it and prints the fix. The usual fixes on a fresh Omarchy box:

```bash
sudo pacman -S python-evdev      # pointer (uinput)
sudo pacman -S tesseract tesseract-data-eng   # OCR
sudo pacman -S wtype grim         # keyboard and screenshot
```

The `pointer` row is the one to watch: if `/dev/uinput` is not writable by you, `cu click`
falls back to nothing and fails loudly rather than silently doing the wrong thing.

## Source and install

Source, tests and the Omarchy bar plugin live in `~/Projects/agent-cu`
(github.com/JonatanChinchilla/agent-cu). To put `cu` on this machine's `$PATH`:

```bash
cd ~/Projects/agent-cu && ./scripts/install.sh
```
