# agent-cu

A computer-use driver for a Hyprland/Wayland desktop: one command, `cu`, that lists
windows, focuses them, screenshots them, clicks, types, reads accessibility trees and OCRs
a window back into text. No root, no daemon, no X11, no cloud.

It exists because this desktop has no working computer-use path: XWayland is empty, the
portal exports no `RemoteDesktop`, and the Omarchy assistant has no Orca runtime. The
primitives that *do* work here — `hyprctl`, `grim`, `wtype`, `/dev/uinput`, AT-SPI,
`tesseract` — are what `cu` composes, with every one of them behind an adapter so a broken
desktop degrades one capability instead of the whole tool.

## Install

```bash
cd ~/Projects/agent-cu
./scripts/install.sh          # `cu` on $PATH + the skill for every agent on the machine
./scripts/install-plugin.sh   # the Omarchy bar widget
cu doctor                     # the map of what works right now
```

`install.sh` writes `~/.local/bin/cu` (a launcher over `src/`) and symlinks
`skills/agent-cu` into `~/.agents/skills`, `~/.claude/skills`, `~/.codex/skills` and
`~/.pi/agent/skills`, so every AI agent on this PC finds the same instructions. It is
idempotent.

## Use

```bash
cu doctor                         # one row per capability, with evidence and a fix line
cu windows                        # every mapped window: address, class, geometry, title
cu focus 0x556e2d6a4100           # address: is the stable way to name a window
cu shot -w herdr-app -o /tmp/w.png
cu click herdr-app --at 640,540   # a point inside the window, closed-loop to 2 px
cu tree -w herdr-app              # AT-SPI elements (GTK only)
cu read -w herdr-app              # screenshot + OCR into text
cu type "hello" -w herdr-app      # type into a window
cu type "SELECT 1" -w herdr-app --submit   # type and press Return, one process
cu key ctrl+s
cu move 800 500                   # absolute pointer position, closed-loop
cu shot -w herdr-app -o /tmp/w.png --json  # also writes /tmp/w.png.json (its geometry)
cu click herdr-app --shot /tmp/w.png --pixel 160,96  # re-resolve a pixel from that shot
cu read -w herdr-app --upscale 2    # double density before OCR, for small text
```

Every subcommand takes `--json`. Exit codes are `0` ok, `1` a capability failed, `2` a
malformed call. Start every session with `cu doctor`.

A screenshot pixel can go stale: `--shot/--pixel` re-derives the desktop point from the
geometry recorded beside the PNG and refuses the click if the window moved. Use `--point`
to check a desktop coordinate against its window, or `--no-sidecar` if you only want the
image.

## How it works

| capability | primitive | why |
|---|---|---|
| windows, focus | `hyprctl clients -j`, `hyprctl repl` | the compositor is the only witness on Wayland; `hyprctl dispatch <verb>` is broken on this build, so focus goes through `hl.dispatch(hl.dsp.focus(...))` in the Lua REPL |
| screenshots | `grim` | output is multiplied by the monitor scale, so `Shot.to_desktop()` inverts it; a window is clamped to its monitor first; a `<png>.json` sidecar keeps the geometry for a later click |
| pointer | `/dev/uinput` via `python-evdev` | absolute positioning is impossible, so it is closed-loop: move, read `hyprctl cursorpos`, repeat |
| keyboard | `wtype` | uinput key events are dropped by the focused clients here; `wtype` is the path that lands |
| tree | AT-SPI (`python-gobject`) | GTK publishes a tree; Electron, Qt and terminals do not — "degraded", not "broken" |
| OCR | `tesseract` | the fallback that makes a tree-less window readable |

The reasoning is in `docs/adr/`. The vocabulary is in `CONTEXT.md`. If you are an agent
working on this repo, read `AGENTS.md` first.

## Layout

```
src/agentcu/        the driver: ports, adapters, Session, CLI
tests/              unit tests over fakes + gated integration tests
skills/agent-cu/    the machine-wide skill every agent reads
plugin/             the Omarchy bar widget
docs/               spec, tickets, ADRs, agent config, this plugin's docs
scripts/            install.sh, install-plugin.sh
```

## Development

```bash
uv run --with pytest --python 3.13 python -m pytest                # 153 unit tests, no desktop
CU_INTEGRATION=1 uv run --with evdev --with PyGObject --with pytest --python 3.13 \
  python -m pytest -m integration                                  # real desktop, incl. a GTK probe
```

Unit tests run against fakes that encode the traps the real desktop showed: a non-linear
pointer gain that defeats a one-shot move, a monitor at scale 1.6 (and a second at 1.0), a
rotated panel, a laptop beside a remote monitor with a hole between them, a window that
is unmapped, one that hangs off an edge. Integration tests only run with
`CU_INTEGRATION=1` because they move focus and the cursor on the real machine; the ones
that need a second monitor skip themselves on this one-monitor workstation.

## License

MIT.
