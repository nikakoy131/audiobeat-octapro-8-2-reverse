---
description: "Task list for the main mixer window of the desktop app"
---

# Tasks: Main mixer window of the desktop app

**Input**: Design documents from `specs/002-main-mixer-screen/` (plan.md, spec.md, research.md,
data-model.md, contracts/engine-api.md, contracts/mixer-ui.md, contracts/vm-harness.md,
quickstart.md)

**Tests**: requested (constitution III: new behaviour comes with a test; owner: tests first, VM
scenario with screenshots per component). In every phase the test task comes first and must fail
before the implementation task.

**Repository and areas**: there is one repository, the project root `.` (worktree branch
`002-main-mixer-screen`). Every task starts with `(repo ., area: <area>)`; areas: `setup`,
`engine` (Python sidecar, `src/octapro/`), `client` (Rust `app/crates/engine-client`), `shell`
(Tauri Rust `app/tauri/src-tauri`), `ui` (TypeScript `app/tauri/src`), `harness` (`app/vm/`),
`vm-run` (build on the host, push, run a scenario in the VM), `ci`, `docs`, `review`.

**Rules for every task**: no manual test steps (hardware is not connected; end-to-end checks run
in the VM against the emulator). Builds happen on the host with user-space tools; the VM only runs
the emulator, wine and built binaries. **4 cores: one heavy job at a time** (cargo/tauri builds,
PyInstaller, VM scenarios never in parallel with each other). `[P]` only marks light tasks on
different files. Commit after each task with the noreply identity; never push.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup (shared infrastructure, cleanup, reference data)

- [X] T001 (repo ., area: setup) Confirm the worktree is on branch `002-main-mixer-screen`, run the Python gate (`uv run ruff check src tests && uv run mypy src && uv run pytest`) and the app gate (`app/vm/check.sh` equivalents on the host: `cd app && cargo fmt --check && cargo clippy --workspace -- -D warnings && cargo test --workspace`; `cd app/tauri && npm ci && npm run typecheck && npm test`); record the baseline counts in the commit message of T002
- [X] T002 (repo ., area: setup) Remove the Slint prototype and its curve crate (research.md C15): delete `app/proto-slint/` and `app/crates/eq-math/`, set `members = ["crates/engine-client", "tauri/src-tauri"]` in `app/Cargo.toml`, regenerate `app/Cargo.lock` with `cargo update --workspace` (offline if possible), `cargo check --workspace` clean
- [X] T003 (repo ., area: ci) Tests first: change `tests/test_app_build_workflow.py` to assert that `.github/workflows/app-build.yml` builds the engine and the Tauri app on ubuntu/macOS/Windows, has no test step and contains no `slint`/`proto-slint`; then remove the Slint step and artefact paths from `.github/workflows/app-build.yml` (and its header comment); run `actionlint` (pinned release, not vendored) if available
- [X] T004 (repo ., area: harness) Remove Slint from the harness: delete `app/vm/scenarios/eq-slint.sh` and `app/vm/scenarios/metrics-slint.sh`; drop the `slint` target from `app/vm/build.sh`, `app/vm/push-artifacts.sh`, `app/vm/measure.sh`, `app/vm/run-all.sh`; drop the Slint library checks from `app/vm/doctor.sh`; remove Slint comments from `app/vm/scenarios/eq-common.sh`; keep `app/vm/report.py` and `tests/test_vm_report.py` unchanged (history of the decision report)
- [X] T005 (repo ., area: docs) Remove Slint mentions from `app/README.md` and from the "Project Layout" lines of `CLAUDE.md` (never the Autoflow section); state that `specs/001-desktop-app-foundation/decision-report.md` is kept as history
- [X] T006 [P] (repo ., area: harness) Tests first in `tests/test_vm_crop.py` (stdlib PNG round trip, crop rectangle, nearest-neighbour zoom), then implement `app/vm/crop.py` per research.md C13 (outputs only under `app/vm/out/`)
- [X] T007 (repo ., area: ui) Tests first in `tests/test_layout_json.py` (every element id of contracts/mixer-ui.md present with our rect and `ref` rect inside 1200 × 700, `repeat` pitches 88/31/16, ≤ 10 `deliberate_differences` each with a reason, `car.markers` has ten distinct channels 1..10, `fidelity.default_tol` = 4), then write `app/shared/layout.json` version 3 with the fields of data-model.md "Layout entities" and the reference rectangles of contracts/mixer-ui.md / research.md A7 (our rect initially equal to the reference rect); colours from research.md A7 incl. `ch_colors[10]`
- [ ] T008 (repo ., area: harness) Make the original's baseline screenshots available to this worktree without committing them: by convention the local baseline directory is given in `OCTAPRO_UI_REF` (used later by `app/vm/fidelity.py`, T030, and the `mixer-fidelity` scenario, T060); add a check to `app/vm/doctor.sh` that reports whether `$OCTAPRO_UI_REF` (or the newest `app/vm/out/ui-reference/<run_id>/`) contains `15-eq-band-selected.png` and `01-launch.png`; if neither exists, `app/vm/vm.sh start && app/vm/run-scenario.sh ref-original` re-creates them; finish with `app/vm/assert_untracked.sh`
- [ ] T009 [P] (repo ., area: harness) Tests first in `tests/test_vm_delaymap.py` (parse a shim log excerpt with `### marker k` labels into `{k: ch, ms}` and the inch entry into `inch_per_ms`), then implement `app/vm/delaymap.py` and the original-app scenario `app/vm/scenarios/ref-delay-map.sh` per contracts/vm-harness.md (wine, click the connection button, close the tips window, for k = 1..10 double-click marker k's value and type `k/10`, then IN + `1`, then MS; never open a dialog)
- [ ] T010 (repo ., area: harness) Re-measure the reference: with `app/vm/crop.py` make zoomed crops (local-only, `app/vm/out/measure/`) of every element of contracts/mixer-ui.md in `15-eq-band-selected.png` and `01-launch.png` (window offset 200, 150), correct the `ref` rectangles and pitches in `app/shared/layout.json` (numbers only, no images committed), rerun `tests/test_layout_json.py`, then `app/vm/assert_untracked.sh`
- [ ] T011 (repo ., area: vm-run) Run `app/vm/run-scenario.sh ref-delay-map` in the VM (emulator only, no dialog confirmed); turn its output with `app/vm/delaymap.py` into the marker → channel mapping and `inch_per_ms`, write them into `layout.json` `car.markers[].ch` and `car.inch_per_ms` (plain numbers), and note the evidence (scenario, date, log lines as text) in `specs/002-main-mixer-screen/research.md` C9; if the original cannot be driven, keep the working default and record that in C9

**Checkpoint**: Slint gone, gates green, layout v3 with measured reference numbers, car mapping known.

---

## Phase 2: Foundational (engine API first, then shared client/UI/harness foundations)

**⚠️ No user-story work starts before this phase is complete.**

### Engine API additions (contracts/engine-api.md)

- [ ] T012 [P] (repo ., area: engine) Tests first in `tests/test_transport_fake.py`: a delay write and a speaker-type write change the next `channel.read` of that channel (data-model.md ChannelState.delay_ms, ChannelState.speaker_type); source, delay-unit, link and master-mute writes are acknowledged and change no channel block
- [ ] T013 (repo ., area: engine) Implement the T012 behaviour in `src/octapro/transport/fake.py` (research.md C5), reusing existing parsers/encoders; no new packet layouts
- [ ] T014 (repo ., area: engine) Tests first in `tests/test_engine_methods.py` for the nine new methods of contracts/engine-api.md: `dry_run` packet equals the named builder's bytes for representative values (speaker types data-model.md Enumerations, sources, units, link groups, solo 9 packets equal `solo_packets`), range errors −32004 (delay 25 ms, overlapping groups), −32602 (unknown enum, `ch: 0` for channel methods), `master.set_mute` produces selector `0x0d` only, `channel.read_all` returns ten ChannelState objects, `engine.hello.methods` lists all methods, NOT_CONNECTED without a device for non-dry-run calls
- [ ] T015 (repo ., area: engine) Write the golden transcripts `tests/golden/engine/mixer_writes.jsonl`, `mixer_solo.jsonl`, `mixer_errors.jsonl`, `mixer_read_all.jsonl` (fake transport, exact `packet_hex` from the builders), update the `engine.hello` reply in the existing `tests/golden/engine/hello_connect_read.jsonl` to the longer method list, and make sure `tests/test_engine_golden.py` runs them all
- [ ] T016 (repo ., area: engine) Implement the nine methods in `src/octapro/engine/methods.py` and the enum name maps in `src/octapro/engine/serialize.py` (data-model.md WriteResult.packets_hex for `channel.solo`); each method calls exactly one existing builder/helper; no factory reset, preset, routing, bridge, sensitivity, noise-gate, all-channel reset or raw-packet method; T012–T015 green; Python gate clean
- [ ] T017 (repo ., area: engine) Tests first in `tests/test_engine_smoke_client.py` for a `--mixer` mode of `app/engine/smoke_client.py` (dry-run call of every new method, checks replies), implement it, then rebuild the frozen engine on the host with `app/engine/build.sh` (heavy job) and run the smoke client against it with `--transport fake`

### Client and shell

- [ ] T018 (repo ., area: client) Tests first in `app/crates/engine-client/tests/coalesce.rs`: generic string keys (`eq:1:12`, `gain:2`, `master`, `delay:3`, `hpf:1`, `lpf:1`), ≤ 1 send per 33 ms per key, independent keys, final value on flush, `drop_pending()` discards everything (research.md C6)
- [ ] T019 (repo ., area: client) Implement the generic keyed coalescing writer in `app/crates/engine-client/src/coalesce.rs` and `src/lib.rs` (`write_coalesced(method, key, params)`, `flush(key)`, `drop_pending()`), replacing the EQ-only API; update `app/crates/engine-client/tests/client.rs`; `cargo test -p engine-client` and clippy clean
- [ ] T020 (repo ., area: shell) Update `app/tauri/src-tauri/src/main.rs`: commands `engine_call`, `write_coalesced`, `write_flush`, `write_drop`, `metrics_line`, `layout_dump` (writes the JSON to `OCTAPRO_LAYOUT_DUMP`), remove `eq_set_band_coalesced`/`eq_flush`; drop pending writes on `event.connection` disconnected; `app/tauri/src-tauri/tauri.conf.json`: inner size 1200 × 700, not resizable, title "OctaPro 8.2", identifier `dev.octapro.desktop`; `cargo clippy -p octapro-tauri -- -D warnings` clean

### UI foundation (app/tauri)

- [ ] T021 (repo ., area: ui) Tests first (vitest) in `app/tauri/tests/format.test.ts`, `scales.test.ts`, `store.test.ts`, `writer.test.ts`, `connection.test.ts`: formats and unit conversions of research.md C11/C9 (cm 34.0 per ms, inch from `layout.json`), fader/slider scales (C11), reducer for every action of data-model.md "Actions" incl. clamping to data-model.md EqBand.gain_db/EqBand.q/EqBand.freq_hz, ChannelState.gain_db, ChannelState.delay_ms, data-model.md MixerState.master (volume_db −60..+6), solo logic incl. soloing a second channel while one is soloed (the original's macro is repeated as is, spec Edge Cases) and link logic (C10), input ignored unless `MixerState.connection` is `"connected"`, session-only reset on connect (C8); writer maps each action to the engine method and coalescing key of data-model.md; connection: auto-connect, retry every 2 s unless `MixerState.user_disconnected`, subscribe + `master.read` + `channel.read_all` after connect, pending writes dropped on disconnect (fake timers, fake invoke)
- [ ] T022 [P] (repo ., area: ui) Implement `app/tauri/src/format.ts` and `app/tauri/src/scales.ts` until their tests pass
- [ ] T023 (repo ., area: ui) Implement `app/tauri/src/store.ts` (MixerState, ChannelView, reducer) until `store.test.ts` passes
- [ ] T024 (repo ., area: ui) Implement `app/tauri/src/writer.ts`, `app/tauri/src/connection.ts` and update `app/tauri/src/engine.ts` (invoke wrappers for the T020 commands) until `writer.test.ts` and `connection.test.ts` pass
- [ ] T025 (repo ., area: ui) Tests first in `app/tauri/tests/layout.test.ts` (v3 loader, element lookup, repeated ids for n = 1..10, dump shape of data-model.md LayoutDump incl. `values`), then implement `app/tauri/src/layout.ts` (v3) and `app/tauri/src/layout-dump.ts` (collects `data-layout` rects and canvas item rects, calls `layout_dump`)
- [ ] T026 (repo ., area: ui) Tests first in `app/tauri/tests/dropdown.test.ts` and `assets.test.ts` (drop-down opens/closes with click and Escape, picks a value; every asset is an inline SVG string with no external reference), then implement `app/tauri/src/views/dropdown.ts`, `app/tauri/src/views/assets.ts` (research.md C16) and the new window skeleton in `app/tauri/index.html`, `app/tauri/src/main.ts`, `app/tauri/src/theme.css` (1200 × 700 absolute layout from `layout.json`, colours from research.md A7, empty panels with `data-layout` ids)

### Harness foundation

- [X] T027 [P] (repo ., area: harness) Tests first in `tests/test_vm_geom.py` for the v3 commands of contracts/vm-harness.md (`element`, `point`, `fader`, `slider`, `xslider`, `cell`, `marker`), then update `app/vm/geom.py`
- [ ] T028 [P] (repo ., area: harness) Tests first in `tests/test_vm_packetcheck.py` for the expectation kinds `builder_packets` (ordered subsequence, keepalives/reads interleaved, `helper: solo_packets`) and `count_cmd` (data-model.md "Harness records"), then implement them in `app/vm/packetcheck.py` and `app/vm/check_packets.py`
- [ ] T029 [P] (repo ., area: harness) Tests first in `tests/test_vm_expected_values.py`, then implement `app/vm/expected_values.py` (host side: replay table → fake-device fixture → project parsers → display texts per value id in the formats of research.md C11)
- [ ] T030 [P] (repo ., area: harness) Tests first in `tests/test_vm_fidelity.py` (pass within tolerance, fail beyond, deliberate differences excluded, missing ids fail, report shape data-model.md FidelityReport), then implement `app/vm/fidelity.py` (rect comparison, `fidelity.json` + `fidelity.md`; optional `side-by-side.png` and `blend.png` with stdlib PNG, local-only output)
- [ ] T031 (repo ., area: harness) Write `app/vm/scenarios/mixer-common.sh` (launch `octapro-tauri` with `OCTAPRO_TRANSPORT=hid`, engine path, Xvfb variables and `OCTAPRO_LAYOUT_DUMP=$RUN/layout-dump.json`; wait for window "OctaPro", `windowmove 0 0`, `windowfocus`, inert first click, wait for the green connection button via `pixel.py`; helpers `drag`, `type_into <id>`, `pick <dropdown-id> <entry>` built on `geom.py`) per contracts/vm-harness.md

**Checkpoint**: engine API extended and frozen engine rebuilt; client, shell, store, writer,
connection, layout, harness helpers ready; window skeleton renders.

---

## Phase 3: User Story 1 - Connect and see the amp's current state (Priority: P1) 🎯 MVP

**Goal**: the window connects by itself and shows every value read from the amp in all regions.

**Independent Test**: `mixer-connect` in the VM: green button, layout-dump values equal the
emulator's values, disconnect/reconnect behaviour, no write packets.

- [ ] T032 [US1] (repo ., area: ui) Tests first in `app/tauri/tests/topbar.test.ts` and `display.test.ts`: top bar renders logo, status text, connection button states (data-model.md MixerState.connection), device list from MixerState.device_count, source selectors showing MixerState.master; inactive Route/Option/Bridge/Save/Call/PEQ/"Link>>" send nothing; every region shows the values of a sample MixerState (strip texts, EQ table cells, filter boxes incl. "OFF", delay values in ms) with the ids of contracts/mixer-ui.md
- [ ] T033 [US1] (repo ., area: ui) Implement `app/tauri/src/views/topbar.ts` (connection button click → connect/disconnect per research.md C7, device selector, status text with tooltip, inactive buttons) and wire it in `app/tauri/src/main.ts`
- [ ] T034 [US1] (repo ., area: ui) Implement display-only `app/tauri/src/views/strips.ts`, `app/tauri/src/views/main-strip.ts` and `app/tauri/src/views/link-row.ts` (CH buttons with selection, speaker-type text, fader knob positions from `scales.ts`, mute/solo icons, gain and phase boxes, link checkboxes, "Link>>")
- [ ] T035 [US1] (repo ., area: ui) Move the 001 graph into display-only `app/tauri/src/views/eq-graph.ts` (plot rect, axis, grid and labels per contracts/mixer-ui.md "Graph rules", numerals, caption, per-channel colours, 0 dB line distinct from the curve, H/L markers, Pass overlay) and add display-only `app/tauri/src/views/eq-table.ts` and `app/tauri/src/views/eq-sliders.ts`; delete `app/tauri/src/graph-view.ts`, `app/tauri/src/eq-graph.ts`, `app/tauri/src/badge.ts` and adapt their tests (`app/tauri/tests/eq-graph.test.ts` → graph geometry tests of the new module, `eq-math.test.ts` unchanged)
- [ ] T036 [US1] (repo ., area: ui) Implement display-only `app/tauri/src/views/xover.ts` and `app/tauri/src/views/car.ts` (our car drawing, ten markers from `layout.json car.markers`, values in the current unit, MS/CM/IN boxes), connect all views to the store in `app/tauri/src/main.ts`, emit the `ready` metrics line and the layout dump after the first populated draw; `npm run typecheck && npm test` green
- [ ] T037 [US1] (repo ., area: harness) Write `app/vm/scenarios/mixer-connect.sh` and `mixer-connect.expect.json` per contracts/vm-harness.md (open/populated → emulator stopped → red, click ignored → emulator restarted → green and re-read → user disconnect, no retry for 5 s → click → green → close, no engine process left; READ_BLOCK of all ten channels after each connect, no write packet, channel-0 guards); compare `layout-dump.json` values with `app/vm/expected_values.py`; delete `app/vm/scenarios/shell-connect.sh` and `shell-connect.expect.json`
- [ ] T038 [US1] (repo ., area: vm-run) Build on the host (`app/vm/build.sh all`, heavy, alone), `app/vm/vm.sh start`, `app/vm/push-artifacts.sh`, `app/vm/run-scenario.sh mixer-connect`; fix until it passes with one screenshot per step under `app/vm/out/<run_id>/mixer-connect/`

**Checkpoint**: MVP: a window that connects and shows the whole amp state.

---

## Phase 4: User Story 2 - Channel strips: level, mute, solo, phase, speaker type (Priority: P1)

**Goal**: every strip control and the Main column are operable.

**Independent Test**: `mixer-strips` in the VM: exact builder packets for each action, rate limit
on the fader drag, screenshot per step.

- [ ] T039 [US2] (repo ., area: ui) Tests first in `app/tauri/tests/strips.test.ts`: pointer drag on `fader_n` and `main_fader` → `set_gain`/`set_master` actions with values from `scales.ts`, coalesced keys, flush on pointer-up; gain/Main box edit (Enter, focus-out, invalid text reverts); mute icon, S (solo on/off updates the other strips per data-model.md MixerState.solo; S on a second channel while one is soloed repeats the macro for the new channel), phase box, speaker drop-down (data-model.md ChannelState.speaker_type), Main mute; CH button selects the channel; nothing happens while disconnected
- [ ] T040 [US2] (repo ., area: ui) Make `app/tauri/src/views/strips.ts` and `app/tauri/src/views/main-strip.ts` operable (pointer capture for drags, `requestAnimationFrame` redraw, writer calls); tooltips "not read back from the amp" on Main mute (research.md C8)
- [ ] T041 [US2] (repo ., area: harness) Write `app/vm/scenarios/mixer-strips.sh` and `mixer-strips.expect.json` per contracts/vm-harness.md (`builder_packets` for every step in order, `count_cmd` for CH2 gain during the drag, channel-0 guards)
- [ ] T042 [US2] (repo ., area: vm-run) Rebuild the app on the host (heavy, alone), push, run `app/vm/run-scenario.sh mixer-strips`, fix until it passes with screenshots

---

## Phase 5: User Story 3 - EQ section: graph, table, sliders, Pass and RST (Priority: P1)

**Goal**: the full EQ workflow of the original on the selected channel, with overlays.

**Independent Test**: `mixer-eq` in the VM: last band packets within tolerance, Pass/RST packets,
overlay sends nothing, CH5 packets at `0x05b7`, curve check at 250 Hz on CH5.

- [ ] T043 [US3] (repo ., area: ui) Tests first in `app/tauri/tests/eq-graph.test.ts`, `eq-table.test.ts`, `eq-sliders.test.ts`: hit-testing numerals (highest band wins ties), drag → `set_band` with snapping, arrow handles at the bandwidth ends from Q (contracts/mixer-ui.md formula, ≥ 12 px), arrow click ±0.1 Q and wheel ×/÷ 1.1 within data-model.md EqBand.q, table edits of Q/Gain/Freq clamped to data-model.md EqBand.q, EqBand.gain_db, EqBand.freq_hz, slider drag, selection highlighted in numeral/column/slider together, channel-list overlay toggles (no write), Pass toggles data-model.md ChannelView.eq_bypass, RST → `eq.reset` then `channel.read`
- [ ] T044 [US3] (repo ., area: ui) Make `app/tauri/src/views/eq-graph.ts` operable (drag, wheel, arrows, channel list overlays at the right edge)
- [ ] T045 [US3] (repo ., area: ui) Make `app/tauri/src/views/eq-table.ts` and `app/tauri/src/views/eq-sliders.ts` operable, plus the Pass and RST buttons (Pass tooltip per research.md C8)
- [ ] T046 [US3] (repo ., area: harness) Write `app/vm/scenarios/mixer-eq.sh` and `mixer-eq.expect.json` per contracts/vm-harness.md (reuse the curve check of `app/vm/curvecheck.py` with the v3 plot rect); delete `app/vm/scenarios/eq-web.sh`, `app/vm/scenarios/eq-common.sh`, `app/vm/scenarios/eq.expect.json`
- [ ] T047 [US3] (repo ., area: vm-run) Rebuild (heavy, alone), push, run `app/vm/run-scenario.sh mixer-eq`, fix until it passes with screenshots

---

## Phase 6: User Story 4 - HPF and LPF panels (Priority: P2)

**Goal**: filter type, slope and frequency for the selected channel, with the curve updating.

**Independent Test**: `mixer-xover` in the VM: exact `build_hpf`/`build_lpf` packets, LPF "OFF" =
20600 Hz.

- [ ] T048 [US4] (repo ., area: ui) Tests first in `app/tauri/tests/xover.test.ts`: type/slope drop-downs and ◀ ▶ steps (stop at the first/last entry, research.md C11), log slider drag (coalesced `hpf:<ch>`/`lpf:<ch>`), box edit clamped to data-model.md Crossover.freq_hz with "OFF" at 20 Hz (HPF) / 20600 Hz (LPF), slope values from data-model.md Crossover.slope_db_oct, type from Crossover.type; every change carries all three values
- [ ] T049 [US4] (repo ., area: ui) Make `app/tauri/src/views/xover.ts` operable and redraw the curve on change
- [ ] T050 [US4] (repo ., area: harness) Write `app/vm/scenarios/mixer-xover.sh` and `mixer-xover.expect.json` per contracts/vm-harness.md
- [ ] T051 [US4] (repo ., area: vm-run) Rebuild (heavy, alone), push, run `app/vm/run-scenario.sh mixer-xover`, fix until it passes with screenshots

---

## Phase 7: User Story 5 - Input source, device selection and delay panel (Priority: P2)

**Goal**: both source selectors, device selector, delay values, unit boxes and marker selection.

**Independent Test**: `mixer-source-delay` in the VM: source, unit and delay packets incl. the cm
and inch conversions and the 20.01 ms clamp.

- [ ] T052 [US5] (repo ., area: ui) Tests first in `app/tauri/tests/sources.test.ts` and `car.test.ts`: low/high source pick → writes with the names of data-model.md Enumerations; low selector follows `event.knob` source (MixerState.master.low_source) even after a write; device pick sets MixerState.device_index for the next connect; unit boxes exclusive (MixerState.delay_unit) and re-format values; delay edit converts to ms and clamps to data-model.md ChannelState.delay_ms; marker click selects its channel (MixerState.selected_marker, selected_ch); high-source and unit tooltips per research.md C8
- [ ] T053 [US5] (repo ., area: ui) Make the source and device selectors in `app/tauri/src/views/topbar.ts` and the car panel in `app/tauri/src/views/car.ts` operable
- [ ] T054 [US5] (repo ., area: harness) Write `app/vm/scenarios/mixer-source-delay.sh` and `mixer-source-delay.expect.json` per contracts/vm-harness.md (marker positions and the inch factor from `layout.json`, i.e. the T011 result)
- [ ] T055 [US5] (repo ., area: vm-run) Rebuild (heavy, alone), push, run `app/vm/run-scenario.sh mixer-source-delay`, fix until it passes with screenshots

---

## Phase 8: User Story 6 - Channel link checkboxes (Priority: P3)

**Goal**: link groups around the selected channel, sending the original's sequence.

**Independent Test**: `mixer-link` in the VM: packet sequence equal to research.md A7.

- [ ] T056 [US6] (repo ., area: ui) Tests first in `app/tauri/tests/link-row.test.ts`: tick/untick builds MixerState.groups per research.md C10, selected channel's own box ticked and fixed, tick sends `eq.set_bypass(m, bypass[selected])` then `link.set`, untick only `link.set`, groups never overlap, tooltip per C8
- [ ] T057 [US6] (repo ., area: ui) Make `app/tauri/src/views/link-row.ts` operable
- [ ] T058 [US6] (repo ., area: harness) Write `app/vm/scenarios/mixer-link.sh` and `mixer-link.expect.json` per contracts/vm-harness.md
- [ ] T059 [US6] (repo ., area: vm-run) Rebuild (heavy, alone), push, run `app/vm/run-scenario.sh mixer-link`, fix until it passes with screenshots

---

## Phase 9: User Story 7 - Looks like the original, verified with screenshots (Priority: P1)

**Goal**: full-window fidelity against the original and a complete, reviewable VM run.

**Independent Test**: `mixer-fidelity` passes for both baselines; `run-all.sh` passes every
scenario and writes `summary.md`.

- [ ] T060 [US7] (repo ., area: harness) Write `app/vm/scenarios/mixer-fidelity.sh` and `mixer-fidelity.expect.json` (disconnected window with the engine but no emulator, then connected with CH1 and band 1 selected; layout dump each time; `app/vm/fidelity.py` against `OCTAPRO_UI_REF` baselines `01-launch.png` and `15-eq-band-selected.png`; side-by-side and blend images, local-only)
- [ ] T061 [US7] (repo ., area: vm-run) Rebuild (heavy, alone), push, run `app/vm/run-scenario.sh mixer-fidelity`; adjust our rectangles in `app/shared/layout.json` and the CSS/canvas code in `app/tauri/src/` until every element is within 4 px or listed (with a reason) in `deliberate_differences` (≤ 10 entries, research.md C12); rerun the affected story scenarios if coordinates changed; `app/vm/assert_untracked.sh`
- [ ] T062 [US7] (repo ., area: harness) Replace `app/vm/scenarios/metrics-web.sh` and `metrics-common.sh` by `app/vm/scenarios/metrics-app.sh` (start to ready with all ten channels, idle CPU, drag fps on band 12 and on a fader, release-to-packet, bundle size of the deb plus the engine directory); `app/vm/measure.sh app` writes `app/vm/out/metrics/app.json`; extend `tests/test_vm_metrics*.py` if the record shape changes
- [ ] T063 [US7] (repo ., area: vm-run) Run `app/vm/measure.sh app` (alone) and check SC-003..SC-005 (ready < 3 s, ≥ 30 fps, ≤ 100 ms, idle CPU < 3 %, bundle < 60 MB); fix regressions
- [ ] T064 [US7] (repo ., area: harness) Update `app/vm/run-all.sh` to the scenario list of contracts/vm-harness.md and make it write `app/vm/out/<run_id>/summary.md` (per scenario: result, packet check, expectation details, links to every screenshot, fidelity table, metrics); then run it end to end in the VM (alone) until every scenario passes

---

## Phase 10: Polish & cross-cutting concerns

- [ ] T065 (repo ., area: setup) Final gates on the host: Python gate (`uv run ruff check src tests && uv run mypy src && uv run pytest`) and app gate (`cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace` in `app/`; `npm ci && npm run typecheck && npm test` in `app/tauri`); `actionlint` on `.github/workflows/app-build.yml`
- [ ] T066 (repo ., area: docs) Docs sync: `CLAUDE.md` "Project Layout" (engine methods, `app/tauri/src/views/`, harness helpers `fidelity.py`, `crop.py`, `expected_values.py`, `delaymap.py`, removed Slint/eq-math; never the Autoflow section); `app/README.md` (what the window does, limitations: inactive dialog buttons, session-only states of research.md C8, macOS/Windows build-only, how to run with `OCTAPRO_TRANSPORT=fake`); `PROTOCOL.md` pointers only (engine method per command in a short "Desktop app" note, and the T011 evidence for the car-marker mapping and the inch factor under "Delay unit", marked as observed in the original app under emulation); `specs/002-main-mixer-screen/quickstart.md` adjusted to the final commands
- [ ] T067 (repo ., area: review) Public-repo review (constitution I) of `git diff origin/master...HEAD` plus untracked files: no personal data (names, e-mails other than the noreply identity, home paths, host names, LAN IPs, MAC/serial numbers), no vendor material (no reference screenshots, crops, side-by-side or blend images, no copied strings or assets; `app/vm/assert_untracked.sh` passes), no secrets, no word "crack"; write the result (checked items, deliberately omitted items) into `specs/002-main-mixer-screen/review.md` for the owner's push decision
- [ ] T068 (repo ., area: docs) From the main checkout log completion with `.specify/scripts/bash/progress.sh 002-main-mixer-screen needs-owner "T068: the app and the full VM run with screenshots are ready for the owner's review; nothing pushed"`; do not push, open a PR, merge or tag

---

## Dependencies & execution order

- Phase 1 → Phase 2 → stories. T010 needs T006 and T007; T011 needs T009 and a running VM; T008
  before T010.
- Phase 2 order: engine T012 → T013, T014/T015 → T016 → T017 (frozen engine); client T018 → T019
  → shell T020; UI T021 → T022/T023 → T024 → T025 → T026; harness T027–T030 any time after
  T007; T031 after T027.
- US1 (Phase 3) needs all of Phase 2. US2..US6 each need US1 (display views exist) but not each
  other; recommended order is the priority order US2 → US3 → US4 → US5 → US6 because every phase
  ends with a heavy rebuild and a VM run, and only one heavy job runs at a time. US5 needs T011's
  mapping. US7 needs US1..US6.
- Polish after US7; T067 and T068 last.

## Parallel opportunities (light tasks only; heavy jobs never in parallel)

- Phase 1: T006 and T009 alongside T003–T005.
- Phase 2: T012 with T018 and T021 (different areas); T022 next to T023 once tests exist;
  T027–T030 together.
- Inside each story: the test task and the scenario script (e.g. T039 and T041) touch different
  files and can be written in parallel; the `vm-run` task always runs alone.

## Implementation strategy

1. MVP = Phase 1 + Phase 2 + US1: a window that connects and shows the whole state (`mixer-connect`
   passes).
2. Add US2 (levels) and US3 (EQ): the app is usable for most tuning; each ends with its scenario.
3. Add US4, US5, US6; then US7 fidelity, metrics and the full run.
4. Stop at T068 for the owner: no push until the owner has seen the app and the VM run.
