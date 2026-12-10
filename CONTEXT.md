# CONTEXT

Ubiquitous language for `agent-cu`, the computer-use driver every AI agent on this
machine shells out to. If you need a word that is not here, add it in the same commit
that introduces it.

## The problem

Agents on this box cannot see or touch the screen. There is no `orca` runtime
(`~/.config/orca/orca-runtime.json` absent), `xdotool` only speaks X11 and there is no
XWayland client, and Hyprland exposes no `RemoteDesktop` portal. So the driver is built
from the pieces that *do* work here, verified on 2026-12-10:

| Piece | Verdict |
|---|---|
| `hyprctl clients -j` / `activewindow -j` / `cursorpos` | reliable |
| `hyprctl dispatch <verb> ...` | **broken** on Hyprland 0.57.2 (Lua config): `')' expected near ...` |
| `hyprctl repl` + `hl.dispatch(hl.dsp.focus({window = "address:..."}))` | works, this is the focus path |
| `hl.dsp.event("focuswindow address:...")` in the same REPL | **no-op** — prints a Dispatcher, never moves focus |
| `wtype` | types real text into the focused window |
| `grim -g "x,y WxH"` | captures; output is multiplied by the monitor scale |
| `/dev/uinput` + `python-evdev` | pointer injection works with the `dev_ia` ACL, no root |
| AT-SPI via `python-gi` | tree + `do_action` on GTK only; `get_extents` returns 0,0 |
| tesseract | available for reading pixels when there is no tree |

## Glossary

### Session
The single object a caller holds. Composes the adapters below and exposes them as
verbs: `windows`, `focus`, `shot`, `tree`, `click`, `type`, `key`, `read`, `doctor`.
A Session never decides *what* to click; it executes and reports.

### Window
One mapped toplevel as Hyprland reports it. Identity is the **address**
(`0x556e2d5faa10`). Also carries `class`, `title`, `pid`, `at` (x, y), `size` (w, h),
`workspace`, `monitor`, and `xwayland`. Addressing a window by `class:` or `title:`
substring is a **Query**.

### Query
The string a caller uses to name a window: `address:0x...`, `class:herdr-app`,
`title:^CU probe$`, or a bare substring matched against the title first, then the class.
A query resolving to more than one window is an error listing the candidates, never a
silent pick. `active` addresses the focused window.

### Geometry
A rectangle in Hyprland *logical* layout coordinates: `x,y wxh`. This is the
coordinate space of `hyprctl clients`, `hyprctl cursorpos`, and `grim -g`. It is **not**
the pixel space of a Shot unless the monitor scale is 1.

### Monitor
One output: a `name`, an `id` (the `window.monitor` field), its logical `geometry`, its
`scale` and its `transform`. `hyprctl monitors -j` reports `width`/`height` in **device
pixels**; the domain value is the transformed device size divided by the scale (ADR 0006).
A 90°/270° `transform` swaps width and height first: 3840x2160 at transform 1 and scale
1.6 is 1350x2400 logical, not 2400x1350. On this workstation DP-1 is 3840x2160 physical
at scale 1.6, transform 0, so its logical rectangle is 2400x1350 — exactly where
`cursorpos` stops.

### Desktop
The monitor layout as one value: `tuple[Monitor, ...]`. It is the **single authority** on
scale and monitor rectangles. `Desktop.scale_for(window)` returns the scale of the monitor
owning that window, else the focused monitor's; `Desktop.region_for(window)` gives the
rectangle a capture is clamped to; `Desktop.bounding_box()` spans every monitor, but
`Desktop.on_an_output(x,y)` — not the bounding box — decides whether the pointer can reach
a point (ADR 0007). Nothing downstream re-derives a scale from a window (ADR 0005).

### Shot
One PNG written by `grim`. A Shot records `path`, `geometry`, `scale` and `pixels`
(width × height of the file). Because `grim` multiplies the region by the monitor scale,
`pixels = geometry.size × scale`; a caller mapping an image coordinate back to the
desktop divides by `scale`. Never guess the scale: read it from `monitors -j`.

`cu shot` also writes `<png>.json` beside the image with the geometry it captured. A
point from that shot is re-resolved against the live window and monitor before a click; a
moved window or a changed scale is a `StaleTarget` error, not a silent wrong click (ADR
0009).

A window is **clamped to its monitor** before grim sees it, so a window that hangs off an
edge is captured up to the edge. A window with no area (minimised, not laid out) or one
entirely outside every output raises a `UsageError` naming the window and its geometry —
never an empty image reported as success.

### Tree
The AT-SPI accessibility tree of one application, as a list of **Element**s. Only GTK
applications populate it on this desktop; Electron, Qt and terminals do not. A Tree is
therefore an *opportunistic* backend, never the primary one.

### Element
One node of a Tree: `role`, `name`, `interfaces`, and a stable **path** — the index
chain from the application root, e.g. `0/0/1`. Elements carry actions (`click`,
`press`) and, on GTK, editable text. A Tree may report zero extents even for visible
elements; an Element's geometry is not trusted for clicking, its actions are.

### Pointer
Absolute cursor targeting built on relative `uinput` motion. Because libinput applies
acceleration, one `REL_X` of `dx` does not move `dx` logical pixels. So a Pointer does
**closed-loop** control: write a clamped, proportional delta, read `hyprctl cursorpos`,
repeat until within tolerance or the attempt budget is spent. Convergence is a promise
of the interface: `Pointer.move_to` either lands within tolerance or raises.

### Keyboard
Text and key input into the **focused** window, via `wtype`. There is no per-window
typing: callers focus first, then type. Multiline text is sent as literal lines plus
`Return`, because `wtype` takes a single argument.

### Capability
One row of `cu doctor`: a name (`windows`, `focus`, `shot`, `pointer`, `keyboard`,
`tree`, `ocr`), a state (`ok`, `degraded`, `missing`), and the evidence that decided it
(the binary, the device path, the failing probe). Degraded means "works, with a caveat
the caller must know" — e.g. tree: `degraded`, "GTK only".

## Command surface

```
cu doctor [--json]
cu windows [--json]
cu focus <query>
cu shot [--window <query> | --geometry x,y wxh] [--out PATH] [--scale S] [--json]
cu tree [--window <query>] [--depth N] [--json]
cu click [query] [--element PATH | --at x,y | --shot PNG --pixel x,y | --point x,y]
         [--button left|right] [--no-focus] [--json]
cu move <x> <y> [--json]
cu type <text> [--window <query>] [--submit] [--submit-key KEY] [--json]
cu key <keys...> [--window <query>] [--json]
cu read [--window <query>] [--upscale FACTOR] [--json]
```

`cu shot` writes `<png>.json` beside every capture unless `--no-sidecar` is given. A pixel
from that shot is re-resolved against the live layout; a window that moved or an output
whose scale changed raises a stale-target error (`capability: pointer`) and no click is
sent. `cu move`/`cu click` refuse a point that is inside the bounding box but on no output,
before entering the pointer loop.

Every command exits `0` on success, `2` on a usage error, and `1` on an actionable
failure whose message names the capability that was missing.