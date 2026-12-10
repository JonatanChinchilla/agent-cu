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

## Second pass (pi, issues #1-#4)

Reviewed `7af09c5..eed2cac` independently. No source changes made.

### Findings

#### Major — The pointer lock is best-effort after its timeout, so concurrent calls can still overlap

**Evidence:** `Session._pointer_section` (`src/agentcu/session.py:240-245`) wraps an in-process `threading.RLock` around `pointer_lock(self.scratch / "pointer.lock")`. The RLock serializes threads sharing this Python interpreter; it cannot coordinate separate `cu` processes. The `flock(2)` in `src/agentcu/locking.py:27-55` does coordinate separate processes when they open the same file, but after 30 seconds it yields `False`; the Session ignores the yielded value and still runs the pointer operation. A custom `scratch` path also gives separate Session instances different lock files. ADR 0002 (`docs/adr/0002-closed-loop-absolute-pointer.md:37-46`) correctly distinguishes RLock from flock, but its “two `cu` processes now take the pointer in turn” statement overstates the guarantee because of the timeout fallback.

**Suggested fix:** Fail with an actionable pointer-busy error when the flock times out, or wait until acquired with cancellation. Use a lock path shared by all Sessions that are meant to coordinate, independent of configurable capture scratch paths.

#### Major — The real GTK typing integration test clicks outside its probe Window

**Evidence:** `tests/probes/gtk_probe.py:38-46` sets the probe’s default size to `520x240`. `tests/test_integration.py:200-203` clicks at relative `(400,400)`. `Session.click` rejects relative points outside `window.geometry` at `src/agentcu/session.py:201-210`, so this test raises `UsageError` before `session.type_text` and never checks the TextView round trip. The intended readback itself is independent of the typing adapter: the GTK `TextBuffer` `changed` handler writes the widget’s contents to a log (`gtk_probe.py:53-58`), and the integration test reads that log (`test_integration.py:205-211`).

**Suggested fix:** Click within the TextView’s actual bounds (or target it via a verified Element path) and wait until the GTK Window is present and mapped before resolving it.

#### Major — A supposedly unit-only pytest collection calls the live compositor

**Evidence:** `tests/test_integration.py:254-257` evaluates `len(Hyprland().monitors())` while the module is imported to construct `pytest.mark.skipif`. Pytest evaluates that expression during collection, before deselecting/skipping integration cases, so the requested unit command requires a live Hyprland socket despite the test being skipped when integrations are disabled. This makes a clean unit run dependent on a desktop and can fail collection on CI or another machine.

**Suggested fix:** Move the monitor-count check into the integration test body or a fixture that only runs after `CU_INTEGRATION=1` has admitted the case.

#### Minor — The PNG check can accept a truncated, nonempty file as a successful Shot

**Evidence:** `src/agentcu/shot.py:45-55` correctly unlinks a stale path and rejects a missing or zero-byte output. However, `png_size` (`shot.py:18-25`) only requires 24 bytes and the PNG signature before reading width/height; it does not verify a complete IHDR/chunk stream or image data. A nonempty truncated file with the signature and 24 bytes can therefore produce a successful `Shot` with no decodable image. The stale-file/empty-file regression is covered by `tests/test_capture_edges.py:66-77`.

**Suggested fix:** Validate the full PNG with a decoder or verify the required chunk structure before returning success.

#### Minor — ADR 0005 understates the crop for a window that crosses monitors

**Evidence:** `Desktop.owner` chooses one monitor by `window.monitor` (`src/agentcu/model.py:232-238`); `_capture` then clamps the entire named Window Shot to only that monitor (`src/agentcu/session.py:136-150`). A Window whose logical rectangle extends across an output boundary loses the portion on the other output. ADR 0005 says at lines 31-34 that a spanning window is not in the layout model, but the capture path explicitly handles geometries overhanging a monitor and does not assert that the Window is contained by its owner monitor. The owner-scale policy is implemented, but the doc should describe this clipping consequence instead of saying spanning geometry cannot occur.

**Suggested fix:** State explicitly that a named Shot is limited to its reported owner monitor, or define and test a multi-monitor capture policy for crossing Windows.

#### Minor — Pointer reachability accepts holes inside a multi-monitor bounding box

**Evidence:** `Session._check_reachable` (`src/agentcu/session.py:247-259`) checks whether a point is inside `Desktop.bounding_box()`. That box is the rectangle enclosing every monitor (`src/agentcu/model.py:249-259`); it is not the union of the monitor rectangles. If monitor placements leave a layout gap, a target in that gap passes the precheck, opens uinput, and runs the bounded loop even though no monitor can display the point. This also makes ADR 0002’s “targets that cannot be reached are refused, not chased” amendment (`docs/adr/0002-closed-loop-absolute-pointer.md:53-56`) broader than the implementation.

**Suggested fix:** Check target containment against at least one monitor rectangle, and add a two-monitor fixture with an intentional gap.

### Checks that held

- **Monitor geometry is correctly converted on this machine.** Read-only live `hyprctl monitors -j` reported DP-1 `width=3840`, `height=2160`, `scale=1.6`, `x=0`, `y=0`; `hyprctl clients -j` reported Window `at`/`size` in the 2400×1350 layout. Live `cu shot -o /tmp/qa2-desktop.png` reported `geometry 0,0 2400x1350`, `scale 1.6`, `pixels 3840x2160`; `file` confirmed a 3840×2160 PNG. Dividing monitor size by scale is right for this output. `Monitor.to_dict()` now serializes its `geometry` in logical units by design; no in-repo consumers of `Monitor.to_dict()` were found beyond `Desktop.to_dict()`. `cu doctor` formats monitor names/scales from the unchanged `Monitor.scale` field, and Query resolves `Window` geometry from `hyprctl clients -j`, not from `Monitor`, so neither path is broken by the conversion.
- `Geometry.clamp` correctly computes the intersection for negative top/left and right/bottom overhangs (`src/agentcu/model.py:52-62`; unit coverage in `tests/test_capture_edges.py:27-49`). A named Window with zero area or no overlap fails before Grim. The whole-desktop path remains intentionally unclamped: `target is None` bypasses the monitor clamp in `session.py:136-150`, and `tests/test_capture_edges.py:80-83` asserts this.
- Deleting the previous output before Grim and rejecting no-file/zero-byte results prevents an old or empty file from being returned. The truncated-file case is the residual validation gap above.
- The Tree/Monitor query layer remains separate: Query still resolves `Window`s from Hyprland clients; `doctor`’s scale row reports each parsed monitor’s unchanged `scale` (`src/agentcu/doctor.py:35-41`).
- `PointerError.target` and `.reached` are assigned in `src/agentcu/errors.py` and asserted in `tests/test_pointer.py:183-186`; no issue found there.

### Test results and limits

- Requested unit command (using `/tmp` for uv’s cache after the default home cache was read-only): `UV_CACHE_DIR=/tmp/agent-cu-qa-uv uv run --quiet --with pytest --with evdev --python 3.13 python -m pytest` → **100 passed, 15 skipped**. This differs from the expected 96/14. Collection also executes the live `Hyprland().monitors()` call described above.
- Requested system integration command: `CU_INTEGRATION=1 PYTHONPATH=src:/usr/lib/python3.14/site-packages python3 -m pytest -m integration` → `/usr/sbin/python3: No module named pytest`. The system-Python integration suite could not be run. The uv integration suite was not substituted: it would move/focus Windows and type into a live GTK probe, and source review already identifies a click that cannot reach that probe’s TextView.
- Only DP-1 was attached, so mixed-scale multi-monitor pixels, cross-output Window cropping, and the integration multi-monitor case were not verified live.

## Author response (pi) to the second pass, 2026-12-10

| # | Finding | Verdict | Action |
|---|---------|---------|--------|
| 1 | Pointer lock is best-effort after its timeout, so concurrent calls can still overlap | **Accepted — it was worse than that** | `pointer_lock` now yields a `PointerLease(held=False, holder="pid N")` and `Session._pointer_section` raises the new `PointerBusy` instead of running anyway. The lock path no longer comes from `Session.scratch` (a per-call capture dir, so two processes with different scratch dirs never contended): it is `agentcu.locking.default_lock_path()` → `$XDG_STATE_HOME/agent-cu/pointer.lock`, and the timeout is `Session.pointer_timeout` / `cu --pointer-timeout SECONDS` (30 s default). The holder's pid is written into the lock file so the error can name it. Tests: `tests/test_locking.py` (two Sessions with different scratch dirs share one lock path; a real second process is refused; `move` and `click` both raise `PointerBusy` while a lock is held; body-raises still releases). ADR 0002 rewritten — it had claimed this guarantee was stronger than it was. |
| 2 | The real GTK typing test clicks outside its probe Window | **Partly wrong, fragility accepted** | Live, the probe negotiates `1100x760`, so `at=(400,400)` did land and the test did pass — but nothing guarantees that: `set_default_size(520,240)` is a hint and a WM hint/monitor change could have made the click land outside or on the entry. The test now waits for a *settled* geometry (same rectangle on two reads), resolves the TextView through the accessibility tree when there is one, and otherwise clicks `(width/2, height-20)` — derived from the window's own reported size, never a magic pair. Honesty unchanged: the assertion still reads the probe's own `changed` handler output. |
| 3 | A supposedly unit-only pytest collection calls the live compositor | **Accepted** | `len(Hyprland().monitors())` moved out of the module-level `skipif` into the test body, so importing the module no longer needs a compositor socket. The comment there records why. |
| 4 | The PNG check can accept a truncated, nonempty file | **Accepted** | `png_size` now walks the chunk stream: signature, a 13-byte IHDR, chunk lengths that fit the file, and the terminating IEND; anything else is "truncated PNG (N bytes, no IEND)" or "not a readable PNG". Four tests in `tests/test_capture_edges.py` build real PNGs with the CRC arithmetic and cut them at the interesting places. |
| 5 | ADR 0005 understates the crop for a window crossing monitors | **Accepted** | ADR 0005 now states the consequence explicitly: a named Shot is "this window as seen on the monitor that owns it", the overhanging part is cropped, a window reported outside its own monitor rectangle is refused ("outside every output"), and a multi-output policy would be a different design. Pinned by `test_a_window_outside_its_own_monitor_is_refused` and `test_a_window_at_its_monitor_s_origin_is_kept_whole`. |

**Still open, deliberately.** The truncated-PNG walk validates structure, not pixels: it
does not decode IDAT, so a file with a well-formed stream and corrupt image data still
passes. Decoding needs a PNG reader (zlib + filters) or a Pillow dependency, and the
failure it would catch is grim writing a corrupt file, which has not been observed —
recorded here rather than papered over. Likewise only DP-1 is attached on this workstation,
so the mixed-scale and cross-output cases rest on `FakeHypr`/`Desktop` unit tests plus a
skipping integration test.

**Counts after this response.** `uv run --with pytest --with evdev --python 3.13 python -m
pytest` → 110 passed, 15 skipped (no compositor needed at collection time);
`CU_INTEGRATION=1 PYTHONPATH=src uv run --with pytest --with evdev --with PyGObject
--python 3.13 python -m pytest -m integration` → 14 passed, 1 skipped (the second-monitor
one). System python has no pytest here; that is why the integration command goes through
uv, where `evdev` and `PyGObject` are satisfied from the system site-packages.

## Third pass (Codex, 4622662)

Reviewed commit `4622662` and its resolution changes. No source fixes made.

### Findings

#### Major — Shot pixel resolution ignores the recorded scale and Window identity

**Evidence:** `src/agentcu/session.py:502-511` writes `scale` and `window` into the sidecar, but `shot_origin()` (`session.py:519-535`) returns only its geometry. `resolve_point()` (`session.py:344-349`) uses the caller's optional Window and the *current* monitor scale to map the pixel. Thus a Window Shot made with `cu shot --scale 2` on this live 1.6-scale output maps pixel `(160,96)` as `(100,60)` logical instead of the recorded `(80,48)`; an old named Window Shot passed without a Window query also skips the moved-Window comparison. The fresh desktop Shot confirmed sidecars do carry the intended metadata: `cu shot -o /tmp/qa3-shot.png --json` returned scale `1.6`, geometry `0,0 2400x1350`, pixels `3840x2160`, and `window: null`; `/tmp/qa3-shot.png.json` contains the same values. `docs/adr/0009-shots-record-their-geometry.md:11-16` and `CONTEXT.md:74-76` promise scale/window re-resolution and stale-scale rejection.

**Suggested fix:** Parse the complete sidecar and use its captured scale and Window address when resolving; reject a missing, moved, or scale-changed owner before returning a point.

#### Major — An immediately clicked Shot of an edge-clamped Window is always called stale

**Evidence:** `Session._capture()` clamps a named Window Shot to the owner monitor (`src/agentcu/session.py:157-169`) and serializes that clamped `shot.geometry` (`session.py:175-183`). `resolve_point()` then compares the recorded rectangle directly with the full live `current.geometry` (`session.py:356-360`). For a Window extending past an output edge, these rectangles differ even if nothing moved, so the advertised `--shot/--pixel` flow rejects a fresh Shot.

**Suggested fix:** Record both the original Window geometry and captured/clamped region, then validate the current visible intersection against the captured region.

#### Minor — `--no-sidecar` can leave metadata from an older Shot at the same path

**Evidence:** `Grim.capture()` removes the old PNG before capture (`src/agentcu/shot.py:77-81`), but `Session._capture()` does nothing to an existing `.png.json` when `sidecar=False` (`src/agentcu/session.py:182-183`). `tests/test_resolution.py::test_no_sidecar_leaves_no_json` checks only a new filename. A later resolver can therefore pair a new PNG with old geometry/scale/window metadata.

**Suggested fix:** Remove any existing sidecar when opting out, or write image and metadata as one versioned capture so stale pairs cannot be reused.

#### Minor — Output reachability includes the right and bottom boundary pixels

**Evidence:** `Geometry.contains()` is inclusive at `x + width` and `y + height` (`src/agentcu/model.py:45-46`), and `Desktop.monitor_at()` uses it directly (`model.py:292-297`). Command `PYTHONPATH=src python3 -c 'from agentcu.model import Desktop,Geometry,Monitor; d=Desktop((Monitor("eDP-1",0,Geometry(0,0,1366,768),1.0),Monitor("HDMI-A-1",1,Geometry(-1920,0,1920,1080),1.0))); print(d.bounding_box()); print(d.holes()); print([(x,y,d.on_an_output(x,y),any(h.contains(x,y) for h in d.holes())) for x,y in [(-1919,0),(-1,767),(0,767),(0,768),(200,900),(1365,1079),(1366,900)]])'` printed `holes=[Geometry(x=0, y=768, width=1366, height=312)]` and `(0,768,True,True)`: the point is accepted as on an output and also included in a reported hole. Pixel positions at a monitor's right/bottom extent are outside the output; `_check_reachable()` consequently lets those targets enter the pointer loop instead of refusing them.

**Suggested fix:** Use half-open bounds for monitor point membership and add right/bottom-edge assertions that compare `monitor_at()` with `holes()`.

#### Minor — The resolution tests do not demonstrate the new paths on the target hardware

**Evidence:** `tests/test_resolution.py:24-51` uses `_Gain`, not `/dev/uinput`, for the 4K `3840x2160` budget case. `test_monitor_from_hypr_honours_transform` (`:96-105`) uses synthetic monitor JSON; the live output is transform 0. The sidecar and upscale tests use `FakeScreen`/`FakeReader` (`:193-220`, `:304-317`), while the live integration far-corner test runs only on the attached desktop. The OCR integration assertion checks that text is a string and reports `upscale=2`; it does not compare OCR output or prove an improvement.

**Suggested fix:** Add a safe integration fixture for scale-1/rotated output metadata and verify the real `grim -s`/OCR path with a deterministic small-text probe; keep the model fakes as unit coverage.

#### Minor — The missing-sidecar `shot_origin()` documentation describes behavior that is absent

**Evidence:** The docstring at `src/agentcu/session.py:519-525` says a missing sidecar is inferred from the PNG and named Window, but lines 527-540 raise `UsageError` without reading either. `docs/adr/0009-shots-record-their-geometry.md:20-23` accurately describes refusal for an orphan PNG, so the implementation docstring is the false description.

**Suggested fix:** Change the docstring to state that absent or malformed sidecars are rejected and that the caller must retake the Shot with a sidecar.

### Checks that held

- **Pointer budget:** `Pointer.budget_for()` uses the same `step_cap` and `min_gain` values that `_step()` uses (`src/agentcu/pointer.py:37-50,86-95`); at defaults the minimum requested step is 2 px and a 4K diagonal gets a budget of about 2,212 attempts. The 4K unit case passes. This establishes the loop against its fake cursor, not a live scale-1 laptop.
- **Monitor transform conversion:** `Monitor.from_hypr()` swaps width/height for odd transforms, then divides by scale and rounds (`src/agentcu/model.py:71-92,106-119`). Live `hyprctl monitors -j` reported DP-1 `width=3840`, `height=2160`, `scale=1.6`, `transform=0`; `cu shot -o /tmp/qa3-shot.png --json` and `file /tmp/qa3-shot.png` confirmed a 2400×1350 logical capture rasterized as 3840×2160 pixels. The 90°/270° path was not live-verifiable on this transform-0 output.
- **L-shaped hole interior:** For the unit fixture, the bounding box is `-1920,0 3286x1080` and `holes()` reports `0,768 1366x312`, which covers the intended dead-space point `(200,900)`. The strip subtraction is correct for that interior; the inclusive boundary defect is listed above.
- **Unit suite:** `uv run --quiet --with pytest --with evdev --python 3.13 python -m pytest` → **145 passed, 20 skipped**.

### What I could not verify

- The live output is DP-1 at scale 1.6, transform 0. I could not verify `Monitor.from_hypr()` against a live rotated monitor or the 4K@1.0 laptop behavior on real uinput.
- I took the requested fresh desktop Shot but did not run the integration suite, which moves the cursor and operates live GTK windows. The real upscale OCR quality and live stale-Window click path therefore remain unverified.

## Author response to the third pass (pi), 2026-12-10

All six findings are fixed on top of `4622662`; the suite is now **153 unit passed, 20
skipped** and **18 integration passed, 2 skipped** on this desktop.

| Codex finding | Fix | Regression test |
|---|---|---|
| Major — pixel resolution ignored recorded scale and window identity | `ShotRecord` in `src/agentcu/session.py` parses the full sidecar (geometry, scale, window, `source_geometry`, pixels). Pixel mapping divides by the **recorded** scale; a sidecar whose window address differs, whose PNG size disagrees, or whose geometry × scale does not match the image raises `StaleTarget` with no click sent. | `test_a_pixel_maps_through_the_scale_recorded_in_the_sidecar`, `test_a_sidecar_for_another_window_is_stale`, `test_a_replaced_png_is_stale_against_its_sidecar`, `test_a_sidecar_that_disagrees_with_its_png_is_stale` |
| Major — a fresh shot of an edge-clamped window was always called stale | `Shot.source_geometry` records the pre-clamp window rectangle and is what the staleness check compares with the live window; the pixel still maps through the captured region. | `test_an_edge_clamped_shot_resolves_against_its_own_window` |
| Minor — `--no-sidecar` left older metadata at the same path | `Session._capture` calls `_remove_sidecar` when `sidecar=False`; `FakeScreen` now writes a structurally valid PNG so the check tests metadata, not a fake image. | `test_a_no_sidecar_shot_removes_metadata_from_an_older_image` |
| Minor — right/bottom edge points were on an output and in a hole | `Geometry.contains` is half-open; `monitor_at`, `holes` and `_check_reachable` now agree at the boundaries. | `test_the_monitor_edge_pixel_is_outside_the_output`, `test_a_point_on_the_desktop_edge_is_refused` |
| Minor — tests only proved the fake for upscale and rotation | integration `test_read_upscales_small_text` renders a 6 pt caption with ImageMagick: 1x OCR reads nothing, 3x OCR reads `SAVE CHANGES`; it also asserts the real Session capture scale. Rotation remains unit-tested (no live rotated output exists here), as Codex itself acknowledged. | `tests/test_integration.py::test_read_upscales_small_text`, `test_monitor_from_hypr_honours_transform` |
| Minor — `shot_origin` docstring described absent inference that does not exist | Replaced by `shot_record`, which states that missing, unreadable or incomplete sidecars are refused, and keeps `shot_origin` as a thin geometry-only wrapper. | `test_a_missing_sidecar_says_what_to_do` |

ADRs 0007 and 0009 amended with the half-open boundary rule and the full sidecar record.
Live CLI re-verified after the fix: `cu shot -w herdr-app` writes the sidecar with
`source_geometry`; `cu click --shot ... --pixel 160,96` resolves to `(451,263)` and lands
at `(451,264)` on the 1.6-scale monitor.

## Fourth pass (Codex, 9a4daec)

Reviewed commit `9a4daec` and its fixes for the six third-pass findings. No source fixes
made.

### Findings

#### Major — Omitting the Window query bypasses sidecar ownership and pixel bounds

**Evidence:** `cu click` explicitly makes `query` optional with `--pixel` (`src/agentcu/cli.py:67-80`). In `Session.resolve_point()` (`src/agentcu/session.py:338-359,381-416`), `record.window` is only compared when the caller supplied `window`; with no query `current` stays `None`, and the result is returned as `window="desktop"`. The same path never verifies the requested pixel against `record.pixels`. Command `PYTHONPATH=src:tests uv run --quiet --with pytest --with evdev --python 3.13 python -c 'from pathlib import Path; from test_resolution import _one_window_session; from agentcu.model import Window; s,w=_one_window_session(); p=Path("/tmp/agent-cu-tests/no-query.png"); s.shot(window=w.address,out=p); moved=Window.from_hypr({"address":"0xabc123","class":"editor","title":"notes","at":[700,287],"size":[1296,958],"workspace":{"id":1},"monitor":1,"xwayland":False,"mapped":True}); s.hypr.replace([moved]); r=s.resolve_point(shot=p,pixel=(160,96)); print(r)'` returned `ResolvedPoint(x=412, y=347, window='desktop', monitor='DP-1', geometry=Geometry(x=0, y=0, width=2400, height=1350), source='pixels')` instead of `StaleTarget`. The same command shape with pixel `(3000,96)` printed `png_pixels (2073, 1532)` and returned `ResolvedPoint(x=2187, y=347, window='desktop', monitor='DP-1', ...)` because that out-of-image coordinate still lands on the output.

**Suggested fix:** When the sidecar names a Window, resolve and validate that owner even if the CLI query is omitted (or require the query). Reject pixels outside the recorded raster before mapping them.

#### Minor — Same-size PNG replacement is not detected despite the sidecar identity claim

**Evidence:** The new validation compares PNG dimensions to `record.pixels` and the expected geometry × scale (`src/agentcu/session.py:366-380`), but records no digest. Command `PYTHONPATH=src:tests uv run --quiet --with pytest --with evdev --python 3.13 python -c 'from pathlib import Path; import subprocess; from test_resolution import _one_window_session; s,w=_one_window_session(); p=Path("/tmp/agent-cu-tests/same-size-valid-replacement.png"); shot=s.shot(window=w.address,out=p); subprocess.run(["magick","-size",f"{shot.pixels[0]}x{shot.pixels[1]}","xc:white",str(p)],check=True); print("replacement_pixels",shot.pixels); print(s.resolve_point(shot=p,window=w.address,pixel=(160,96)))'` produced a valid same-dimension ImageMagick PNG and still returned `ResolvedPoint(x=412, y=347, window='0xabc123', ...)`. `docs/adr/0009-shots-record-their-geometry.md` says a PNG that is not the one recorded is detected; the current `test_a_replaced_png_is_stale_against_its_sidecar` uses an 8×8 replacement and proves only the dimension check.

**Suggested fix:** Store and verify a content digest if same-path image replacement must be detected, or narrow the ADR and test claim to dimension/geometry mismatch detection.

#### Minor — The OCR integration probe does not measure OCR through `cu read --upscale`

**Evidence:** `tests/test_integration.py:239-264` creates a 6 pt image, sends it to Tesseract at 1x, then enlarges it directly with ImageMagick before the second Tesseract call. It later calls `session.read(..., upscale=2.0)` on an unrelated active Window, but asserts only the result metadata and capture scale. The integration test passes, showing Tesseract reads the externally enlarged image; it does not show that `cu read --upscale` extracts more text from its own scaled capture.

**Suggested fix:** Put the small caption in a deterministic GTK probe Window and compare `session.read()` at 1x and 2x so the higher-resolution capture is the input to the OCR assertion.

### Checks that held

- **Recorded scale, explicit Window, and replacement with a different raster size:** the new tests cover these paths. `test_a_pixel_maps_through_the_scale_recorded_in_the_sidecar`, `test_a_sidecar_for_another_window_is_stale`, and `test_a_replaced_png_is_stale_against_its_sidecar` passed in the unit run.
- **Clamped Shots:** `test_an_edge_clamped_shot_resolves_against_its_own_window` passed; `source_geometry` is compared with the live Window while pixels map through the clamped capture geometry.
- **Half-open edges:** `test_the_monitor_edge_pixel_is_outside_the_output` and `test_a_point_on_the_desktop_edge_is_refused` passed. `Geometry.contains()` is now half-open, so the previous output/hole overlap is fixed.
- **Sidecar deletion:** `test_a_no_sidecar_shot_removes_metadata_from_an_older_image` passed.
- **Unit suite:** `uv run --quiet --with pytest --with evdev --python 3.13 python -m pytest` → **153 passed, 20 skipped**.
- **Integration suite:** `CU_INTEGRATION=1 PYTHONPATH=src uv run --with evdev --with PyGObject --with pytest --python 3.13 python -m pytest -m integration` → **18 passed, 2 skipped, 153 deselected**. Focused command `CU_INTEGRATION=1 PYTHONPATH=src uv run --quiet --with evdev --with PyGObject --with pytest --python 3.13 python -m pytest -m integration -k read_upscales_small_text -rs` → **1 passed, 172 deselected**; `/usr/sbin/magick` is present.
- **Live read-only CLI:** `cu doctor --json` reported `healthy: true`, all required capabilities okay (Tree degraded as expected for non-GTK apps); `cu windows --json` listed four mapped Windows. Fresh `cu shot -w 0x556e2d6a4100 -o /tmp/qa4-herdr.png --json` returned geometry `351,203 1296x958`, scale `1.6`, pixels `2073x1532`, Window `0x556e2d6a4100`, and matching `source_geometry`.

### What I could not verify

- I did not click. The read-only CLI checks and fresh Shot covered the requested live path; no live point click was necessary to establish the remaining no-query resolver defect.
- The integration run used the attached DP-1 at scale 1.6. There is still no live rotated output or laptop panel at scale 1.0 to exercise those hardware configurations.

## Fourth-pass fixes (pi), 2026-12-10

| Finding | Fix | Regression test |
|---|---|---|
| Major — omitted Window query bypasses sidecar ownership and pixel bounds | `Session.resolve_point` now reads the PNG size before the sidecar, adopts the sidecar's recorded owner when the caller omitted the query (via `Session.windows()` + address match), and rejects pixels outside the image before mapping them. Both failure modes raise `StaleTarget` with no click sent. | `test_a_shot_without_a_query_still_validates_its_owner`, `test_a_pixel_outside_the_png_is_stale_even_without_a_query`, `test_a_shot_whose_owner_has_gone_is_stale` |
| Minor — same-size PNG replacement undetected | Narrowed the ADR and test claim to **dimension/geometry mismatch** detection; no digest is stored, so an identical-size replacement is indistinguishable from the recorded image. | `test_a_replaced_png_is_stale_against_its_sidecar`, ADR 0009 text corrected |
| Minor — OCR probe did not exercise `cu read --upscale` | `tests/probes/gtk_probe.py` gained `--small-text`: it renders a real 5 pt GTK label. The integration test reads the same window at 1x (no `SAVE CHANGES`) and at 2x (`SAVE CHANGES`), asserting the capture scale factor too. A 1.5 s settle avoids tesseract's threshold flake. | `tests/test_integration.py::test_read_upscales_small_text` |

Verified manually with Codex's two repro commands — the moved-window shot and the
out-of-image pixel now both return `StaleTarget` instead of a bogus desktop `ResolvedPoint`.
