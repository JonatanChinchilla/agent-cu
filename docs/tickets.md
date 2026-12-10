# Tickets — `agent-cu`

**All of T1..T9 implemented on 2026-12-10**; unit suite 153 green and 18 gated integration tests green on this desktop after three Codex QA passes. The QA report and the author's point-by-point responses are in `docs/qa/codex-report.md`. The four verification gaps left by the first pass (GitHub issues #1–#4), the six resolution findings of the next audit, and the six third-pass findings are all closed — see the pass sections at the bottom and ADRs 0006–0009.

Tracer-bullet slices. Each is demoable on its own and sized for one context window.
`Blocked by` names only tickets that genuinely gate it.

## T1 — `cu windows` and `cu doctor` (skeleton)
- **Blocked by**: —
- **Delivers**: installable package + `cu` CLI, Hyprland client parsing from real
  `hyprctl clients -j`, `cu doctor` with capability rows, exit codes, `--json`.
  Demo: `cu windows --json | jq '.[0].address'`, `cu doctor`.

## T2 — `cu focus <query>`
- **Blocked by**: T1
- **Delivers**: `Query` resolution with precedence and `AmbiguousQuery`, focus through
  `hyprctl repl` + `hl.dispatch(hl.dsp.focus({window = "address:..."}))`, verified with
  `activewindow`. Demo: focus a window by address, then `active` matches it.
  **Correction (2026-12-10):** `hl.dsp.event("focuswindow address:...")` prints a
  Dispatcher inside the REPL but does not move focus. The working call is
  `hl.dispatch(hl.dsp.focus(...))`. See ADR 0001.

## T3 — `cu shot`
- **Blocked by**: T1
- **Delivers**: `grim` capture of a window, a geometry, or the whole desktop; `Shot`
  carrying `path`, `geometry`, `scale`, `pixels`; scale probed from `monitors -j` and
  overridable with `--scale`. Demo: shot a window, divide a pixel coordinate by scale,
  land on the same desktop point.

## T4 — `cu click`
- **Blocked by**: T1, T3
- **Delivers**: `Pointer` closed loop over `uinput` + `hyprctl cursorpos`, `--at x,y`
  relative to the window, window focus before click, `PointerError` on budget exhaustion,
  right button support. Demo: click a button in a GTK probe and observe its side effect.

## T5 — `cu type` and `cu key`
- **Blocked by**: T1, T2
- **Delivers**: `wtype` text (multiline aware), named keys, chords, optional
  `--window` that focuses first. Demo: type into a probe entry and read the text back.

## T6 — `cu tree` and element clicks
- **Blocked by**: T1, T3, T4
- **Delivers**: AT-SPI walk to depth limit, element `path`, `interfaces`, extents marked
  untrusted at zero, `cu click <query> --element <path>` using the element action.
  Demo: click a GTK button by element path and see its label change.

## T7 — `cu read` (OCR) and doctor refinement
- **Blocked by**: T3, T6
- **Delivers**: tesseract OCR of a window shot with word boxes when available;
  `doctor` reports `tree: degraded` for GTK-only and `ocr` from the binary probe.
  Demo: read the text of a window with no tree.

## T8 — Skill, docs and the Omarchy bar plugin
- **Blocked by**: T1..T7
- **Delivers**: `skills/agent-cu/SKILL.md` installed for pi/Claude/Codex discovery,
  README with the full verb reference, `plugin/dev_ia.agent-cu` bar widget showing
  driver health, `omarchy plugin validate` clean and `omarchy agent look plugin` image.
  Demo: `cu doctor` green in the bar.

## T9 — Independent QA by Codex through Herdr
- **Blocked by**: T1..T8
- **Delivers**: Codex runs a black-box QA pass on a fresh worktree-free clone, reports
  findings to `docs/qa/codex-report.md`, and every actionable finding gets fixed with a
  regression test. Demo: QA report with no open blockers.
## Second QA pass (Codex, 2026-12-10)

`docs/qa/codex-report.md` carries a second section reviewing the commits that closed
#1–#4. Its one substantive test hazard — the edge tests borrowed an existing Chromium or
media-player window and moved it without restoring — was fixed before the review landed:
the tests now launch their own GTK probe and restore its geometry, or skip.
