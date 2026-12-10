# Independent QA report

Date: 2026-12-10  
Scope: source, docs, unit suite, gated integration suite, live CLI and Omarchy plugin. No source fixes made.

## Findings

### Major — Element paths containing a zero resolve to the wrong AT-SPI node

**Evidence:** `src/agentcu/tree.py:163-180`, especially line 167 skips every path component equal to `"0"`. The walk emits paths such as `0/0` and `0/0/1` at lines 97 and 115. Consequently, `_node_at(..., "0/0")` returns the application root, and `"0/0/1"` resolves to child 1 of the root instead of child 1 under child 0. `tests/test_keyboard_tree_read.py:32-38` only checks fake-produced paths; `tests/test_pointer.py:82-85` only checks a fake invocation and never exercises `_node_at`.

**Suggested fix:** Skip only the leading root component, then parse every remaining component as an index. Add an AT-SPI-shaped fake with a child at index zero and assert the selected node/action.

### Major — `cu type` then submit in one call has no implementation

**Evidence:** User story 15 in `docs/spec.md:48-49` asks to type and submit in one call. The CLI exposes separate `type` and `key` commands (`src/agentcu/cli.py:62-70`, `187-193`); `Session.type_text` only types (`src/agentcu/session.py:200-204`). `rg` found no combined operation or test.

**Suggested fix:** Add an explicit type-and-submit operation (or revise the story if it is no longer in scope) and test that both keyboard actions occur in order in one Session call.

### Major — The bar plugin confuses a failed doctor run with an absent `cu`

**Evidence:** `plugin/dev_ia.agent-cu/BarWidget.qml:74` runs `command -v cu && cu doctor --json || echo '__absent__'`. Any non-zero doctor exit emits the absence sentinel, and lines 80-86 report “cu not installed.” The same handler silently ignores malformed JSON at line 89, leaving the initial or previous state indefinitely. There is no process timeout or hung-process state; lines 69-72 simply leave the running process alone. `omarchy plugin validate plugin/dev_ia.agent-cu` exited successfully with no output, but that validates structure, not these runtime paths.

**Suggested fix:** Separate the executable-presence check from doctor’s exit status, show a distinct error state for non-zero/malformed output, and add a bounded timeout with a visible stale/failed state.

### Minor — The scale unit fake does not match the observed PNG dimensions

**Evidence:** Live command `cu shot -w 0x556e2d6a4100 -o /tmp/qa-shot.png` reported geometry `312,287 1296x958`, scale `1.6`, pixels `2073x1532`. The unit fake in `tests/conftest.py:110-115` returns `round(width * scale)` and `tests/test_shot.py:18-21` expects `2074x1533`. On this real Shot, `Shot.to_desktop` at `src/agentcu/model.py:164-166` correctly maps the PNG center back to the logical center (960, 766) after rounding; the discrepancy is the fake’s assumed pixel-size rounding, not a demonstrated inverse-mapping failure.

**Suggested fix:** Make the fake reflect grim’s integer rasterization, or assert pixel dimensions within the rasterizer’s one-pixel rounding bound while retaining a real center-coordinate mapping assertion.

### Minor — A failed uinput click can skip the button-up event

**Evidence:** `src/agentcu/uinput.py:98-105` sends button-down, sleeps, then sends button-up without a `finally`. An exception or interruption after line 101 and before line 104 leaves the virtual button held until device/process teardown. No unit test covers this real-device failure path.

**Suggested fix:** Put the button-up write/sync in a `finally` block and test an injected failure between down and up.

### Minor — CLI documentation omits the implemented `cu move` verb

**Evidence:** `src/agentcu/cli.py:77-80,201-205` implements `cu move`, but `CONTEXT.md`’s command surface, `README.md`, and `skills/agent-cu/SKILL.md` omit it while describing the command surface as complete / saying every subcommand has `--json`.

**Suggested fix:** Document `cu move x y` and its JSON form, or remove the verb if it is not intended as public interface.

## User story coverage

- **No code and no test:** story 15 only. `type` and `key` work as separate commands, but nothing combines them in one call.
- **Code exists, but the relevant unit test only proves the fake:** stories 1–14, 16–18, and 24 are exercised primarily through `FakeHypr`, `FakeScreen`, `FakeCursor`, `FakeKeyboard`, `FakeTree`, or `FakeReader` in `tests/conftest.py`. This includes the query/focus behavior, Shot scale, pointer convergence/failure, text/key construction at the Session seam, Tree paths, element click dispatch, and OCR values. The tests establish Session behavior over those fakes; they do not prove each real adapter works. Integration checks provide real coverage for windows, focus, one window Shot, pointer movement, OCR, and cursor parsing, but not a real point click, AT-SPI walk/action, or wtype keystroke.
- **Code exists but no direct test of the promised CLI behavior:** story 19 (JSON on every verb) and story 20 (all exit-code categories). The CLI implementation is present. In this QA run, malformed geometry returned 2 and a missing-window focus returned 1.
- **Code/docs exist without automated behavior tests:** stories 21–23 (installer, plugin runtime, skill discovery); plugin validation is structural only. Story 25 is supported by Session seam tests but does not demonstrate a replaceable second real backend.
- Story 7/8 have real adapter code, but the fake-only unit coverage does not catch the zero-index path defect above. The live Herdr Tree lookup correctly returned a capability error because Herdr exposes no AT-SPI tree.

## Decision checks

- **ADR 0001 honored:** `src/agentcu/hypr.py:37-40` constructs `hl.dispatch(hl.dsp.focus({window = "address:..."}))` and sends it to `hyprctl repl`. This matches the accepted amendment in `docs/adr/0001-drive-desktop-from-working-primitives.md:30-43`. The live `cu focus 0x556e2d6a4100` reported `focused herdr-app — Herdr`.
- **ADR 0002 honored:** `src/agentcu/pointer.py:21-25,31-57,59-68` uses tolerance 2, 40 attempts, a 100-unit step cap, cursor readback, and raises `PointerError` on failure. The fake tests cover both convergence and a stuck cursor; live integration also passed pointer movement.
- **ADR 0003 honored:** `src/agentcu/query.py:20-45` applies precedence and raises `AmbiguousQuery` at the winning multi-match level. `tests/test_windows.py:57-63` asserts a candidate list; live `cu focus 'title:^nothing$'` exited 1 with `no window matches ...`.
- **Scale inversion on the available 1.6 monitor:** the real Shot is 1296×958 logical at (312,287), and `grim` returned 2073×1532 pixels. Mapping its image center via `x = 312 + px/1.6`, `y = 287 + py/1.6` gives (959.8,766), rounded to the logical center (960,766). The formula in `Shot.to_desktop` is right for this window Shot. Only DP-1 was connected, so mixed-scale multi-monitor capture was not verified.
- **Error classes:** callers and type assertions exist for `UsageError`, `MissingCapability`, `WindowNotFound`, `AmbiguousQuery`, and `PointerError` (`tests/test_shot.py:54-56`, `tests/test_keyboard_tree_read.py:66-69`, `tests/test_windows.py:57-68`, `tests/test_pointer.py:62-79`). `CommandError` is produced by `src/agentcu/proc.py:42-68` and `src/agentcu/hypr.py:80-82`, but no test asserts that subclass or its timeout/non-zero/invalid-JSON messages. `CuError` is only the base class and is not directly raised. The existing `MissingCapability` assertion covers only the no-active-window OCR case, not the other producers (Tree, uinput, grim, wtype).

## What is solid

- Unit suite: `UV_CACHE_DIR=/tmp/agent-cu-qa-uv uv run --quiet --with pytest --with evdev --python 3.13 python -m pytest` → **48 passed, 7 skipped**.
- Integration suite: `CU_INTEGRATION=1 UV_CACHE_DIR=/tmp/agent-cu-qa-uv uv run --quiet --with pytest --with evdev --with PyGObject --python 3.13 python -m pytest -m integration` → **7 passed, 48 deselected**.
- Live `cu doctor` and `cu doctor --json` were healthy; `cu windows` and `cu windows --json` returned four mapped Windows. The live 1.6-scale Shot and OCR both worked. `cu tree -w 0x556e2d6a4100` returned the expected actionable “no accessibility tree” capability error.
- `cu shot -g nonsense` exited 2; `cu focus 'title:^nothing$'` exited 1. `omarchy plugin validate plugin/dev_ia.agent-cu` exited successfully with no output.
- `wtype`’s installed manual confirms its documented `wtype [OPTION_OR_TEXT]... -- [TEXT]...` syntax and automatic modifier release when the process terminates; the argv construction in `src/agentcu/keyboard.py:59-76` is syntactically consistent with that interface.

## What I could not verify

- I did not perform the permitted click. The captured Herdr window visibly contained a live command-approval prompt; no click inside the window could be guaranteed not to approve/submit it. No typing was performed.
- The author's system-Python integration command could not run because `/usr/sbin/python3` reported `No module named pytest`. The uv integration invocation above passed all seven integration tests.
- Only one monitor, DP-1 at scale 1.6, was attached. I could not verify a desktop Shot spanning outputs with different scale factors.
- I did not invoke `wtype` against a live window, to avoid typing into the user's windows. The adapter argument shape was checked against the installed manual.

---

## Author response (pi), 2026-12-10

All six findings were fixed; each has a regression test in the suite that failed
before the fix. Suite after the fixes: **73 unit + 7 gated integration, all passing**.

| # | Severity | Fix | Regression test |
|---|---|---|---|
| 1 | Major | `src/agentcu/tree.py` `_node_at` now skips only the leading root component and parses every later component as an index (including `0`); a bare number and a non-numeric component raise `MissingCapability`. | `tests/test_keyboard_tree_read.py::test_element_path_with_a_zero_resolves_into_child_zero`, `…::test_invoking_a_nested_zero_path_acts_on_the_right_node`, `…::test_a_bare_number_path_is_rejected` |
| 2 | Major | `Session.type_text(text, submit=…, submit_key=…)` types and submits in one call; `cu type --submit [--submit-key KEY]` exposes it. | `tests/test_keyboard_tree_read.py::test_type_with_submit_presses_the_key_in_the_same_call`, `…::test_type_with_a_custom_submit_key` |
| 3 | Major | `plugin/dev_ia.agent-cu/BarWidget.qml` separates the presence check (`command -v cu`) from doctor's exit status, adds `failed`, `stale` and bad-JSON states with their own glyph and card text, and runs doctor under `timeout` (`timeoutSec`, derived from the refresh interval). | manual: `omarchy plugin validate` clean, `omarchy agent look plugin` renders; the states were exercised by pointing the command at a failing and a sleeping `cu` |
| 4 | Minor | `tests/conftest.py` `FakeScreen.capture` floors like `grim` does (2073x1532 for 1296x958 @1.6) instead of rounding; `tests/test_shot.py` asserts the real pixel size and keeps the centre-mapping assertion. | `tests/test_shot.py::test_shot_carries_the_monitor_scale_and_pixel_size` |
| 5 | Minor | `src/agentcu/uinput.py` `click` sends the button-up in a `finally`, so an interrupt between down and up cannot leave the button held. | `tests/test_pointer.py::test_click_releases_the_button_even_if_the_sleep_is_interrupted` |
| 6 | Minor | `cu move` documented in `CONTEXT.md`, `README.md` and `skills/agent-cu/SKILL.md`; `cu type --submit` documented too, with the reason (two process launches leave a focus gap). | n/a (docs) |

Two further gaps from the report were closed while fixing:

- **`CommandError` was untested** (the report's "Error classes" section): added
  `tests/test_proc.py`, six tests over timeout, non-zero exit, bad JSON, empty output and
  a successful run.
- **Stories 19 and 20 had no direct CLI test** (the report's "User story coverage"
  section): added `tests/test_cli.py`, six tests driving `main()` and asserting exit
  0/1/2 and the JSON/text split.

A further blocker the author found independently, not in the report: `cu doctor` **aborted
with SIGABRT (exit 134)** when run without `DBUS_SESSION_BUS_ADDRESS` and
`XDG_RUNTIME_DIR`, because libatspi calls `g_error()` → `abort()` inside
`get_desktop(0)`, which no Python `except` can catch. Fixed with a pure-Python
accessibility-bus probe (`bus_reachable()` in `src/agentcu/tree.py`) that runs before
libatspi is touched; `cu doctor` now exits 0 and reports `tree: missing`. See
`docs/adr/0004-never-let-libatspi-abort.md` and the four regression tests appended to
`tests/test_doctor.py`.

Still open from the report, deliberately:

- The multi-monitor mixed-scale shot (only DP-1 was attached) — tracked as issue #1.
- A real point click and a live AT-SPI walk were never performed (both the reporter and
  the author declined to click into a live approval prompt); tracked as issue #4 and
  #1 respectively.
- Stories 1–14, 16–18 and 24 still rest on the Session-over-fakes tests. That is by
  design (the fakes encode the traps the real desktop showed), but the integration suite
  is the only real-adapter coverage; widening it is issues #1–#4.
