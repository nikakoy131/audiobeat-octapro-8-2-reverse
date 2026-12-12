---
description: "Task list for the dialogs of the desktop app"
---

# Tasks: Dialogs of the desktop app

**Input**: Design documents from `specs/003-app-dialogs/` (plan.md, spec.md, research.md,
data-model.md, contracts/engine-api.md, contracts/dialogs-ui.md, contracts/vm-harness.md,
quickstart.md)

**Tests**: requested (constitution III: new behaviour comes with a test; owner: tests first, a VM
scenario with screenshots per dialog). In every phase the test task comes first and must fail
before the implementation task.

**Repository and areas**: one repository, the project root `.` (worktree
`.worktrees/003-dialogs`, branch `003-app-dialogs`). Every task starts with `(repo ., area:
<area>)`; areas: `setup`, `engine` (Python sidecar, `src/octapro/`), `shell` (Tauri Rust
`app/tauri/src-tauri`), `ui` (TypeScript `app/tauri/src`), `harness` (`app/vm/`), `vm-run`
(build on the host, push, run a scenario in the VM), `docs`, `review`.

**Rules for every task**: no manual test steps (hardware is not connected; end-to-end checks run in
the VM against the emulator). Builds happen on the host with user-space tools; the VM only runs the
emulator, wine and built binaries; never touch the other VM on the host. **4 cores: one heavy job
at a time** (cargo/tauri builds, PyInstaller, VM scenarios never in parallel). During work run only
the touched scenario; the full run is T048. `[P]` marks light tasks on different files only. Never
add a factory-reset, firmware-update or raw-packet path anywhere. Commit after each task with
`git -c user.name=nikakoy -c user.email=nikakoy131@users.noreply.github.com commit` and the trailer
`Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; never push. Log progress from the main
checkout with `.specify/scripts/bash/progress.sh 003-app-dialogs <state> "<Tnnn>: <sentence>"`.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup and evidence from the original

- [x] T001 (repo ., area: setup) Rebase branch `003-app-dialogs` onto the latest local `002-main-mixer-screen` (research.md C14; resolve conflicts keeping 002's visuals), then record the baseline of the Python gate (`uv run ruff check src tests && uv run mypy src && uv run pytest`) and the app gate (`cd app && cargo fmt --check && cargo clippy --workspace -- -D warnings && cargo test --workspace`; `cd app/tauri && npm ci && npm run typecheck && npm test`) in the commit message of T002; restore `src/octapro/_version.py` if `uv` touched it
- [x] T002 [P] (repo ., area: harness) Tests first in `tests/test_vm_routemap.py` (shim-log excerpts with `### <label>` markers: an IN edit per low source → bank `HL`/`LL` by the changed crosspoint byte of the CMD 0x20 packet; matrix RST that sends CMD 0x20 rows → `rst.packets`; none → `rst.packets == []`; EQ RST label followed by no write → `eq_rst_dialog` from the step note), then implement `app/vm/routemap.py` writing `route-map.json` (data-model.md RouteMap.in_bank, RouteMap.rst, RouteMap.eq_rst_dialog); stdlib only, output only under `app/vm/out/`
- [x] T003 (repo ., area: harness) Write the original-app scenario `app/vm/scenarios/ref-dialogs.sh` per contracts/vm-harness.md (wine, click the connection button, close the tips window, EQ RST → screenshot → close/cancel, Route → cell edit state → Escape, one distinct value per low source into an IN cell, matrix RST → screenshot → cancel if a dialog opens, Route off; never confirm a dialog; each step via `act.sh` with a `### <label>`); screenshots go to `app/vm/out/ui-reference/<run_id>/`
- [x] T004 [P] (repo ., area: harness) Extend `app/vm/doctor.sh`: report whether `$OCTAPRO_UI_REF` (or the newest `app/vm/out/ui-reference/<run_id>/`) holds the dialog baselines `42-routing-matrix.png`, `46-option-menu.png`, `49-option-language.png`, `56-dialog-sensitivity.png`, `59-dialog-noise-gate.png`, `62-dialog-firmware-version.png`, `65-dialog-software-version.png`, `67-dialog-bridge.png`, `69-dialog-save.png`, `71-dialog-load.png` (research.md A6); if missing, `app/vm/run-scenario.sh ref-original` re-creates them
- [x] T005 (repo ., area: harness) Tests first in `tests/test_layout_json.py` (every dialog/matrix id of contracts/dialogs-ui.md present with `ref` inside 1200 × 700 and a `baselines` list (data-model.md "Layout entities" `elements.<id>.baselines`), `fidelity.baselines` has the eleven new names, `fidelity.regions` has an entry per dialog baseline, `repeat.rt_col_pitch` 78 / `rt_row_pitch` 34, `route.in_bank` keys `high_level low_level optical usb_audio` with values `HL`/`LL`, `route.rst` ∈ {`inactive`, `rows`}, ≤ 6 new deliberate differences each with a reason); then re-measure every dialog, menu and matrix element in the reference screenshots with `app/vm/crop.py` (zoomed crops only under `app/vm/out/measure/`, window offset 200, 150) and write the reference rects, baselines, regions and the working-default `route` flags (research.md C4) into `app/shared/layout.json` (our rect = reference rect initially; numbers only, no images committed); finish with `app/vm/assert_untracked.sh`
- [x] T006 (repo ., area: vm-run) Run `app/vm/run-scenario.sh ref-dialogs` in the VM (emulator only, no state-changing dialog confirmed); run `app/vm/routemap.py` on its log; write the result as plain values into `app/shared/layout.json` `route.in_bank`/`route.rst`, measure the EQ RST dialog (if one opened) with `crop.py` and add its `dlg_eq_reset`, `rst_current`, `rst_all`, `rst_cancel` reference rects and the `eq_reset` baseline file name; record the evidence (date, run id, log lines as text) in `specs/003-app-dialogs/research.md` C4 and C5; if the original cannot be driven, keep the working defaults and say so in C4/C5; finish with `app/vm/assert_untracked.sh`

**Checkpoint**: gates green on the rebased branch; reference numbers and the original's unknown behaviours recorded.

---

## Phase 2: Foundational (engine API first, then shared app and harness foundations)

**⚠️ No user-story work starts before this phase is complete.**

### Engine API additions (contracts/engine-api.md)

- [x] T007 (repo ., area: engine) Tests first in `tests/test_engine_dialogs.py` (fake transport): `channel.read` includes `routing` (data-model.md RoutingState.row_hex, RoutingState.levels) equal to `routing_row_from_block`/`routing_levels`; for every new method the dry-run `packet_hex`/`packets_hex` equals the named builders (`routing.set` uses a fresh read, `bridge.set` = [link reset, bridge], `preset.recall` = [recall, link reset], `sensitivity.set` per data-model.md Enumerations sensitivity, `noise_gate.*`, `eq.reset {all: true}` = `build_eq_reset(EQ_RESET_ALL)`); real calls change the stateful fake's read-back (routing level, preset slot via `master.read`, noise-gate threshold); `preset.export` writes 2387 bytes that `parse_dat` accepts (data-model.md ExportResult.bytes); `preset.import` result (data-model.md ImportResult.packet_count, ImportResult.digest, ImportResult.channels, ImportResult.skipped) matches `dat_channel_packets`, nothing is sent for an invalid file, `event.progress` (data-model.md ProgressEvent.done, ProgressEvent.total) arrives for subscribed clients; errors −32004 / −32602 / −32009 / −32001 per the contract table; with a test transport that fails after N packets, `preset.import`, `bridge.set` and `preset.recall` return −32006 with `data.sent_count` = N and send nothing more; `engine.hello.methods` lists every method and contains no factory-reset, firmware or raw method; no new method can address channel 0 except through existing guarded builders
- [x] T008 (repo ., area: engine) Write the golden transcripts `tests/golden/engine/dialogs_writes.jsonl`, `dialogs_presets.jsonl`, `dialogs_files.jsonl`, `dialogs_errors.jsonl` (fake transport, exact builder hex), update the `engine.hello` reply lines in the existing golden files to the longer method list, and teach `tests/test_engine_golden.py` to substitute a temporary path placeholder for `dialogs_files.jsonl`
- [x] T009 (repo ., area: engine) Implement in `src/octapro/engine/methods.py` the ten methods, `eq.reset {all}`, topic `progress` and the composite-failure `data.sent_count`; add `routing` to ChannelState and the sensitivity names in `src/octapro/engine/serialize.py`; add −32009 FILE_ERROR in `src/octapro/engine/rpc.py`; result shapes per data-model.md RoutingState.row_hex, RoutingState.levels, ExportResult.path, ExportResult.bytes, ExportResult.channels, ImportResult.sent, ImportResult.packet_count, ImportResult.digest (sha256 of the concatenated packets), ImportResult.channels, ImportResult.skipped, ProgressEvent.op, ProgressEvent.done, ProgressEvent.total; `preset.save`/`preset.recall` accept data-model.md Enumerations preset slot (1..6) and `sensitivity.set` data-model.md Enumerations sensitivity; each method calls only the builders/helpers listed in research.md A3 (`build_routing_row`, `build_link_reset`, `build_bridge`, `build_preset_save/recall`, `channel_payload_to_dat_block`, `serialize_dat`, `parse_dat`, `dat_channel_packets`, `build_sensitivity`, `build_noise_gate_get/set/onoff`, `build_eq_reset`); `noise_gate.set_threshold` enforces −100..0 dB (research.md C8); T007–T008 green; Python gate clean
- [x] T010 (repo ., area: engine) Tests first in `tests/test_engine_smoke_client.py` for a `--dialogs` mode of `app/engine/smoke_client.py` (dry-run call of every new method, checks replies), implement it, rebuild the frozen engine on the host with `app/engine/build.sh` (heavy job) and run the smoke client against it with `--transport fake`

### Shared app foundation

- [x] T011 (repo ., area: shell) Tests first in `tests/test_tauri_capabilities.py` (reads `app/tauri/src-tauri/capabilities/default.json`, `Cargo.toml` and `app/tauri/package.json`: the dialog plugin is present, the only new permissions are `dialog:allow-save` and `dialog:allow-open`, no `fs`/`shell` permission); then add `tauri-plugin-dialog = "2"` to `app/tauri/src-tauri/Cargo.toml`, register the plugin in `app/tauri/src-tauri/src/main.rs`, add the two permissions, add `@tauri-apps/plugin-dialog` `^2` to `app/tauri/package.json` (update `package-lock.json`, `app/Cargo.lock`); `cargo check --workspace` and the app gate clean
- [x] T012 (repo ., area: ui) Tests first in `app/tauri/tests/store.test.ts` and `writer.test.ts`: reducer handles every new action of data-model.md "Actions — new" (`toggle_route_view`, `select_route_cell`, `set_route`, `open_dialog`/`close_dialog`, `set_sensitivity`, `noise_gate_get`/`noise_gate_set`/`toggle_gate`, `bridge_ok`, `preset_save`/`preset_recall`/`preset_export`/`preset_import`, `eq_reset`); MixerState.view, MixerState.route_sel, MixerState.dialog, MixerState.session (data-model.md, defaults `{false, "6v", true}` restored on every connect), MixerState.engine_version, MixerState.app_version; engine-calling actions ignored while disconnected (dialog shows "Not connected"), an open dialog stays open across a disconnect/reconnect and its actions work again after reconnect; the writer maps each action to exactly the engine calls of the table (including the follow-up reads); no action targets channel 0
- [x] T013 (repo ., area: ui) Implement T012 in `app/tauri/src/store.ts`, `types.ts` (DialogState union per data-model.md DialogState.kind with its extra fields DialogState.sub, DialogState.text, DialogState.message, DialogState.busy, DialogState.pending; RoutingState; MixerState.view, MixerState.route_sel, MixerState.session, MixerState.engine_version, MixerState.app_version), `writer.ts`, `connection.ts` (subscribe topic `progress`, store `engine_version` from `engine.hello`, `app_version` from the Tauri app API, reset `session` on connect); app gate clean
- [x] T014 (repo ., area: ui) Tests first in `app/tauri/tests/modal.test.ts` and `menu.test.ts` (frame at a layout rect with title, × closes, blocker swallows clicks outside, Escape does nothing for dialogs; menu opens below its button, hover highlight, Escape/outside/pick closes, disabled entries do nothing); then implement `app/tauri/src/views/dialogs/modal.ts`, `app/tauri/src/views/dialogs/menu.ts`, dialog/menu/matrix colours in `app/tauri/src/theme.css` and `app/shared/layout.json` `colors` (contracts/dialogs-ui.md "Look"), own SVG icons (×, ↓, →, ▸, check) in `app/tauri/src/views/assets.ts`
- [x] T015 (repo ., area: ui) Tests first in `app/tauri/tests/layout.test.ts`: while a dialog or the matrix is open the layout dump contains its element ids (contracts/dialogs-ui.md) with window-relative rects and the `values` texts named in data-model.md "LayoutDump" (`rt_cell_<r>_<c>`, `ng_field`, `fw_text`, `sw_text`, `ps_active`, `sens_active`, `br_box`); then extend `app/tauri/src/layout-dump.ts` (dump rewritten after every change, as in 002)

### Shared harness foundation

- [x] T016 [P] (repo ., area: harness) Tests first in `tests/test_vm_packetcheck.py`: helpers `routing_rmw` (replays earlier OUT packets of a log through `AmpState.from_replay_table` seeded like the emulator, then `build_routing_row`), `bridge_set`, `preset_recall_seq`, `dat_import` (file relative to the run folder) and kind `dump_values` (data-model.md "Harness records"); then implement them in `app/vm/packetcheck.py` and `app/vm/check_packets.py`
- [x] T017 [P] (repo ., area: harness) Tests first in `tests/test_vm_fidelity.py` and `tests/test_vm_visualdiff.py`: `compare()` uses only elements whose `baselines` contain the requested baseline (absent = `connected`/`disconnected`, so 002 results are unchanged); `score_regions(ours, ref, regions)` uses `fidelity.regions[<baseline>]` when given; then implement in `app/vm/fidelity.py` (`--baseline` accepts the new names) and `app/vm/visualdiff.py`
- [x] T018 [P] (repo ., area: harness) Tests first in `tests/test_vm_geom.py` for `element <dialog-id>`, `rtcell --ch N --col C` and `psbtn --slot N`; implement in `app/vm/geom.py`; add `type_into` and `copy_back` to `app/vm/scenarios/mixer-common.sh` (contracts/vm-harness.md)
- [x] T019 [P] (repo ., area: harness) Tests first in `tests/test_vm_expected_dialogs.py`: for every `app/vm/scenarios/dialog-*.expect.json` present, each `dump_values` text equals the text derived on the host from `AmpState.from_replay_table` after applying the scenario's expected packets (formats as in `app/vm/expected_values.py`: routing integers, gain one decimal, noise gate one decimal, firmware text, active slot `Mn`); add the needed helper functions to `app/vm/expected_values.py` (runs with no expect file present yet)

**Checkpoint**: engine, store/writer, modal/menu frame, layout dump and harness helpers ready; Python and app gates green.

---

## Phase 3: User Story 1 - Route matrix (Priority: P1) 🎯 MVP

**Goal**: Route pill toggles the 14 × 10 matrix; cell edits send read-modify-write routing rows; read-back shows them.

**Independent Test**: scenario `dialog-route` passes (packets via `routing_rmw`, `dump_values` after reopening).

- [x] T020 [US1] (repo ., area: ui) Tests first in `app/tauri/tests/route-matrix.test.ts` and `topbar.test.ts`: Route pill toggles MixerState.view and lights; the matrix renders labels, 140 cells from `channels[*].routing` (data-model.md RoutingState.levels) with orange/blue columns; IN columns follow `master.low_source` and `layout.route.in_bank` (data-model.md "Matrix column model"); click opens the cell with its value selected, Enter/click elsewhere confirms with clamp 0..100, invalid text and Escape revert without a call; `set_route` dispatches the crosspoint name; RST follows `layout.route.rst` (inactive look or the captured rows); eq section and filter panels hidden while the matrix shows, strips and car unaffected; input ignored while disconnected; an open matrix is redrawn from the fresh `channel.read_all` after a reconnect
- [x] T021 [US1] (repo ., area: ui) Implement `app/tauri/src/views/route-matrix.ts`, wire the Route pill in `app/tauri/src/views/topbar.ts`, mount it and switch the EQ/filter views in `app/tauri/src/main.ts`; element ids per contracts/dialogs-ui.md; app gate clean
- [x] T022 [US1] (repo ., area: harness) Write `app/vm/scenarios/dialog-route.sh` and `dialog-route.expect.json` per contracts/vm-harness.md (one screenshot per step, channel-0 guards, `routing_rmw` packets, `dump_values` after reopen); `tests/test_vm_expected_dialogs.py` green for it
- [x] T023 [US1] (repo ., area: vm-run) Build on the host (`app/vm/build.sh tauri`, heavy; engine from T010), `app/vm/push-artifacts.sh`, run `app/vm/run-scenario.sh dialog-route`; fix until it passes; commit fixes only (screenshots stay in `app/vm/out/`)

**Checkpoint**: the matrix works end-to-end against the stateful emulator.

---

## Phase 4: User Story 2 - Save and recall presets (Priority: P1)

**Goal**: Save/Load dialogs with M1..M6; save, recall with link reset and full re-read.

**Independent Test**: scenario `dialog-presets` passes (save M3, change CH1, recall M3, CH1 restored).

- [x] T024 [US2] (repo ., area: ui) Tests first in `app/tauri/tests/presets.test.ts`: Save and Call open `save`/`load` (data-model.md DialogState.kind) with the texts of contracts/dialogs-ui.md, `ps_m1..m6` with MixerState `master.preset_slot` highlighted (none when null); Mn in Save → `preset_save` then close; Mn in Load → `preset_recall`, link groups cleared, full re-read, close; × closes without a call; Export/Import buttons present (wired in US6); actions ignored while disconnected
- [x] T025 [US2] (repo ., area: ui) Implement `app/tauri/src/views/dialogs/presets.ts` (one module for both dialogs) and wire Save/Call in `app/tauri/src/views/topbar.ts`; app gate clean
- [x] T026 [US2] (repo ., area: harness) Write `app/vm/scenarios/dialog-presets.sh` and `dialog-presets.expect.json` per contracts/vm-harness.md (`build_preset_save(3)`, `preset_recall_seq(3)`, READ_BLOCK of all channels after the recall, `dump_values` `ps_active` "M3" and CH1 gain restored; the scenario records the time from the recall click to the layout dump showing the restored gain in `steps.jsonl` and fails above 2 s, SC-003)
- [ ] T027 [US2] (repo ., area: vm-run) Rebuild (`app/vm/build.sh tauri`), push, run `app/vm/run-scenario.sh dialog-presets`; fix until it passes

---

## Phase 5: User Story 3 - Bridge (Priority: P2)

**Goal**: Bridge dialog with session state; OK sends link reset + bridge and clears links.

**Independent Test**: scenario `dialog-bridge` passes.

- [x] T028 [US3] (repo ., area: ui) Tests first in `app/tauri/tests/bridge.test.ts`: dialog shows warning text, `br_box` from MixerState.session (data-model.md MixerState.session `bridged`), OK with a change → `bridge_ok` → `bridge.set` and `groups = []`, OK unchanged / Cancel / × → no call; tooltip "not read back from the amp"
- [x] T029 [US3] (repo ., area: ui) Implement `app/tauri/src/views/dialogs/bridge.ts`, wire Bridge in `app/tauri/src/views/topbar.ts`, refresh the link row after a bridge change (`app/tauri/src/views/link-row.ts`); app gate clean
- [x] T030 [US3] (repo ., area: harness) Write `app/vm/scenarios/dialog-bridge.sh` and `dialog-bridge.expect.json` per contracts/vm-harness.md (link tick first, `bridge_set(true)`, `bridge_set(false)`, exactly two bridge packets, `dump_values` `link_2` unticked)
- [ ] T031 [US3] (repo ., area: vm-run) Rebuild, push, run `app/vm/run-scenario.sh dialog-bridge`; fix until it passes

---

## Phase 6: User Story 4 - Option menu and its dialogs (Priority: P2)

**Goal**: Option menu with Language (English only), disabled Factory Reset, Sensitivity, Noise gate, Firmware/Software Version.

**Independent Test**: scenario `dialog-option` passes, with no factory-reset packet.

- [x] T032 [US4] (repo ., area: ui) Tests first in `app/tauri/tests/option-menu.test.ts`, `sensitivity.test.ts`, `noise-gate.test.ts`, `versions.test.ts`: six entries in the original's order; Language sub-menu with English active and Ukrainian disabled; Factory Reset disabled with a tooltip and no action at all (assert no engine call and no store change); Sensitivity exclusive boxes from MixerState.session `sensitivity` (data-model.md Enumerations sensitivity) → `set_sensitivity`; Noise gate field from MixerState `master.noise_gate_db` (one decimal), Get → `noise_gate_get` → field, Set parses and clamps −100..0 (research.md C8), invalid text reverts without a call, ON/OFF from MixerState.session `gate_on` → `toggle_gate`; Firmware Version shows MixerState.firmware; Software Version shows "<app_version> (engine <engine_version>)"
- [x] T033 [US4] (repo ., area: ui) Implement `app/tauri/src/views/dialogs/option-menu.ts` and wire Option in `app/tauri/src/views/topbar.ts`; app gate clean
- [x] T034 [US4] (repo ., area: ui) Implement `app/tauri/src/views/dialogs/sensitivity.ts`, `noise-gate.ts`, `versions.ts` (texts in our own wording, research.md C11 D7); app gate clean
- [x] T035 [US4] (repo ., area: harness) Write `app/vm/scenarios/dialog-option.sh` and `dialog-option.expect.json` per contracts/vm-harness.md (`build_sensitivity(1/2)`, `build_noise_gate_get()`, `build_noise_gate_set(-80.0)`, `build_noise_gate_onoff(false)`, `count_cmd` for sub 0x12, `dump_values` `ng_field` and `fw_text`, factory-reset guard)
- [ ] T036 [US4] (repo ., area: vm-run) Rebuild, push, run `app/vm/run-scenario.sh dialog-option`; fix until it passes

---

## Phase 7: User Story 5 - EQ reset choice (Priority: P2)

**Goal**: RST opens the current/all choice copied from the original (research.md C5).

**Independent Test**: scenarios `dialog-eq-reset` and the updated `mixer-eq` pass.

- [x] T037 [US5] (repo ., area: ui) Tests first in `app/tauri/tests/eq-reset.test.ts` and update `app/tauri/tests/eq-table.test.ts`: RST opens `eq_reset` (data-model.md DialogState.kind); Cancel/× → no call; Current → `eq.reset {ch}` + `channel.read {ch}`; All → `eq.reset {all: true}` + `channel.read_all`; if T006 recorded that the original has no dialog, instead assert 002's immediate reset and mark US5 dropped in research.md C5
- [x] T038 [US5] (repo ., area: ui) Implement `app/tauri/src/views/dialogs/eq-reset.ts` (layout from T006) and make RST open it in `app/tauri/src/views/eq-table.ts`; app gate clean
- [x] T039 [US5] (repo ., area: harness) Write `app/vm/scenarios/dialog-eq-reset.sh` and `dialog-eq-reset.expect.json` (`build_eq_reset(1)` once, `build_eq_reset(255)` once, re-reads, `dump_values` CH1 band 12 gain "0.0"); update the RST step of `app/vm/scenarios/mixer-eq.sh` (and `mixer-eq.expect.json` if needed) to go through the choice
- [ ] T040 [US5] (repo ., area: vm-run) Rebuild, push, run `app/vm/run-scenario.sh dialog-eq-reset` and `app/vm/run-scenario.sh mixer-eq` (one after the other); fix until both pass

---

## Phase 8: User Story 6 - Export and import preset files (Priority: P3)

**Goal**: Export/Import through the system file dialog; import applies the CLI's packets with progress.

**Independent Test**: scenario `dialog-files` passes (file parses, `dat_import` packets, values restored).

- [x] T041 [US6] (repo ., area: ui) Tests first in `app/tauri/tests/files.test.ts` and additions to `presets.test.ts` (plugin mocked): Export opens the save dialog with filter `*.dat` and default `octapro-preset.dat` in the documents folder or the last folder of the session; cancel → no engine call; success line shows the bytes (data-model.md ExportResult.bytes); Import opens the open dialog, shows "n / total" from `event.progress` (data-model.md ProgressEvent.done, ProgressEvent.total), the result (data-model.md ImportResult.packet_count) or the error text (−32009, data.sent_count), then re-reads everything; the dialog stays open with the result; both ignored while disconnected
- [x] T042 [US6] (repo ., area: ui) Implement `app/tauri/src/files.ts` (plugin wrapper; test-only `OCTAPRO_FILE_PICK` override only if T044 needs it, research.md C7) and wire Export/Import in `app/tauri/src/views/dialogs/presets.ts`; app gate clean
- [x] T043 [US6] (repo ., area: harness) Write `app/vm/scenarios/dialog-files.sh` and `dialog-files.expect.json` per contracts/vm-harness.md (drive the GTK chooser by typing the absolute path, screenshot it, `copy_back` the exported file, host-side parse check, `dat_import` helper, `dump_values` restored CH1 gain and CH2 speaker type; import duration from the click to the result line recorded, must be < 10 s per plan.md)
- [ ] T044 [US6] (repo ., area: vm-run) Rebuild, push, run `app/vm/run-scenario.sh dialog-files`; fix until it passes; if the GTK chooser cannot be driven after two attempts, add the `OCTAPRO_FILE_PICK` override in `app/tauri/src-tauri/src/main.rs`/`app/tauri/src/files.ts`, keep a screenshot of the opened chooser, and record the deviation in `specs/003-app-dialogs/research.md` C7

---

## Phase 9: User Story 7 - Looks like the original (Priority: P1)

**Goal**: every dialog, menu and the matrix within tolerance of the reference, with pixel scores.

**Independent Test**: scenario `dialogs-fidelity` passes for all eleven baselines.

- [x] T045 [US7] (repo ., area: harness) Write `app/vm/scenarios/dialogs-fidelity.sh` and `dialogs-fidelity.expect.json` per contracts/vm-harness.md (for each baseline: open, wait for the dialog's id in the layout dump and record the click-to-dump time in `steps.jsonl` (fail above 300 ms, SC-003), snap dump, screenshot, `fidelity.py --baseline <name> --ref-dir $OCTAPRO_UI_REF --ours <png>`, close; channel-0 guards)
- [ ] T046 [US7] (repo ., area: vm-run) Rebuild, push, run `app/vm/run-scenario.sh dialogs-fidelity`; adjust our rects in `app/shared/layout.json` and styles in `app/tauri/src/theme.css` until every baseline passes or the element is listed as a deliberate difference (D4..D7 of research.md C11, each with a reason, ≤ 6 new); rerun `tests/test_layout_json.py`; finish with `app/vm/assert_untracked.sh`

---

## Phase 10: Polish and cross-cutting

- [x] T047 (repo ., area: harness) Add the seven new our-app scenarios to `app/vm/run-all.sh` (after the 002 list) and make sure `app/vm/runsummary.py` shows the per-baseline fidelity and visual results in `summary.md`; tests first in `tests/test_vm_runsummary.py`, including the timing lines of SC-003
- [ ] T048 (repo ., area: vm-run) Final full run: `app/vm/build.sh all`, `app/vm/push-artifacts.sh`, `app/vm/run-all.sh` (002 + 003 scenarios); every scenario passes, one screenshot per step, no MISMATCH / NO-BUILDER, no factory-reset or channel-0 packet; record the run id and summary path in the commit message
- [ ] T049 (repo ., area: setup) Final gates on the host: Python gate, app gate (`cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace`, `npm ci && npm run typecheck && npm test`), `tests/test_app_build_workflow.py` still passes with the dialog plugin (build-only matrix unchanged, FR-024), `app/vm/assert_untracked.sh`, `git status` shows no stray files (restore `src/octapro/_version.py`)
- [x] T050 (repo ., area: docs) Docs sync: `CLAUDE.md` Project Layout section only (engine methods list, `app/tauri/src/views/dialogs/`, `route-matrix.ts`, `files.ts`, harness `routemap.py`, scenarios `dialog-*`; never the Autoflow section); `PROTOCOL.md` pointer section "Desktop app (feature 003) — engine method per command" next to the 002 one (no new protocol claims); `app/README.md` (dialogs, session-only states incl. bridge/sensitivity/gate on-off, noise gate caution, the dialog plugin, disabled Factory Reset and why); update `specs/003-app-dialogs/quickstart.md` if commands changed
- [ ] T051 (repo ., area: review) Public-repo review (constitution I): review `git diff 002-main-mixer-screen...HEAD` plus untracked files for secrets, personal data (names, home paths, hostnames, LAN IPs, device serials/MACs), vendor material (screenshots, crops, vendor texts copied verbatim, binaries) and wording forbidden by constitution II; write the result (what was checked, what was deliberately left out, open items for the owner) to `specs/003-app-dialogs/review.md`; log `done` with progress.sh

---

## Dependencies & Execution Order

- **Phase 1** (T001–T006): T001 first; T002–T004 [P] after T001; T005 after T004; T006 after T002, T003, T005 (needs the VM).
- **Phase 2** (T007–T019): engine T007 → T008 → T009 → T010; shell T011; UI T012 → T013 → T014 → T015 (after T011); harness T016–T019 [P] after T005. All of Phase 2 before any story.
- **Stories**: US1 (T020–T023) → US2 (T024–T027) → US3 (T028–T031) → US4 (T032–T036) → US5 (T037–T040, needs T006's EQ RST result) → US6 (T041–T044, after US2: same dialog module) → US7 (T045–T046, after all dialogs exist). Stories are independently testable, but they are run in this order because each VM run needs a fresh build and the host runs one heavy job at a time.
- **Polish** (T047–T051) after US7; T051 last.

## Parallel Opportunities

- T002, T003, T004 (different files, light).
- T016, T017, T018, T019 (different harness files).
- Within a story the UI test/implementation tasks are sequential; the scenario task (e.g. T022) can be written while the UI task is reviewed, but VM runs never overlap with builds.

Example (Phase 2 harness):
```text
T016 packetcheck helpers  |  T017 fidelity baselines  |  T018 geom + mixer-common  |  T019 expected dialog values
```

## Implementation Strategy

1. MVP = Phases 1–3 (evidence, engine, foundation, Route matrix): the app can already do routing,
   the most important missing function.
2. Then presets (US2), bridge (US3), Option dialogs (US4), EQ reset choice (US5), files (US6), each
   finished with its own VM scenario and screenshots.
3. Fidelity (US7), the full run, gates, docs and the public-repo review close the feature. Nothing
   is pushed; the owner reviews the VM run first.
