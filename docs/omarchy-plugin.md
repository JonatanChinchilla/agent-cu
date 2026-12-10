# The Omarchy bar plugin

`plugin/dev_ia.agent-cu/` is an Omarchy bar widget. It shows whether the driver is ready
on this desktop and opens the report on click. It is a **read-only** view: it runs
`cu doctor --json` and paints the result. It cannot change the driver's state, and it
never writes.

## What it shows

The repo folder is the source of truth; `scripts/install-plugin.sh` copies it to
`~/.config/omarchy/plugins/dev_ia.agent-cu/`, which is where the shell loads it from live.

| state | glyph | meaning |
|---|---|---|
| ok | `md-robot` | every capability on this desktop is live |
| missing | `md-cursor_default_click`, urgent | doctor ran and a capability it needs is missing |
| failed | `md-alert`, urgent | `cu` exists but doctor exited non-zero or printed malformed JSON |
| stale | `md-alert`, urgent | doctor did not finish within `timeoutSec` |
| absent | `md-robot_outline`, dim | `cu` is not on `$PATH` |

Left click opens a card that reads *"N ok · M degraded · K missing"* and points at
`cu doctor` for the evidence. The tooltip carries the same headline. Right click does
nothing (there is no state to reset).

The four failure states are deliberately distinct: they need different actions from the
human. *absent* means install the driver, *failed* and *stale* mean the driver is broken
(run it in a terminal), *missing* means a package or a permission is missing while the
driver itself is fine. An earlier version collapsed all of them into "not installed",
which sent the human to reinstall a driver that was already there (Codex QA, 2026-12-10).

The widget runs the check on a timer (`refreshIntervalSec`, default 300, minimum 15) and
stops the timer when `cu` is absent, so a machine without the driver costs one failed
lookup and then nothing.

## Manifest

`manifest.json` declares one `bar-widget` entry point, category `AI`, and two settings:

- `refreshIntervalSec` — integer, 15–3600, default 300.
- `showText` — toggles the word "ready" beside the glyph.

The widget also derives `timeoutSec` from `refreshIntervalSec` (a quarter of it, clamped
to 5–60 s) and runs `cu doctor` under `timeout`; a hung probe becomes the *stale* state
instead of a spinner that never resolves.

It uses `activation: "on-demand"` and `allowMultiple: false`, matching `dev_ia.agents`.

## Building on it

The widget is deliberately thin. It shells out to `cu doctor --json` and parses
`{ healthy, capabilities: [{capability, state, evidence, fix}] }`. If a future version
wants a richer panel (per-capability rows, a "run doctor again" button), the data is
already in that one call — extend the card, do not add a second source of truth.

## Validating and installing

```bash
cd ~/Projects/agent-cu
omarchy plugin validate plugin/dev_ia.agent-cu      # schema check, silent when clean
./scripts/install-plugin.sh                         # copy into ~/.config/omarchy/plugins/
omarchy-shell shell reloadPlugins                   # pick it up without a restart
omarchy agent look plugin ~/.config/omarchy/plugins/dev_ia.agent-cu
omarchy plugin enable dev_ia.agent-cu right         # put it on the bar
```

`omarchy agent look plugin` renders the widget on a strip of bar and prints the QML
errors it logged; `--set showText=true` previews the other state.
