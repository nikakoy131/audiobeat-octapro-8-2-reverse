# Implementation Plan: Dialogs of the desktop app

**Branch**: `003-app-dialogs` | **Date**: 2026-12-11 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/003-app-dialogs/spec.md`

## Summary

Make the original's top-bar buttons work in the 002 main window: the Route matrix (in place of the
EQ section and filter panels, read-modify-write routing rows), the Option menu (Language with
English only, Factory Reset disabled, Sensitivity, Noise gate, Firmware / Software Version), the
Bridge dialog, Save / Load with M1..M6 and preset-file Export / Import through the system file
dialog, and the EQ RST choice (current / all channels). The engine API grows additively
(api_version stays 1) with ten methods, one extended method, one result field, one event and one
error code, each mapped to existing builders/helpers and covered by golden transcripts. The web UI
gets a generic modal frame and one module per dialog. Two original behaviours not yet observed
(matrix input bank under Optical/USB audio, matrix RST, the EQ RST dialog's look) are captured
first from the original in the VM without confirming any state-changing dialog. Every story gets a
VM scenario with screenshots, exact packet checks and read-back checks against the stateful
emulator; a per-baseline fidelity comparison (rectangles + pixel scores) covers every dialog.
Details: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.11 (engine methods, harness helpers); Rust stable (Tauri shell);
TypeScript 5.x (web UI); bash (scenarios).

**Primary Dependencies**: existing `octapro` package; Tauri 2 + **new** `tauri-plugin-dialog` 2.x
(crate) and `@tauri-apps/plugin-dialog` 2.x (npm) for the system file dialogs (research C7);
Vite, vitest, happy-dom. No new Python dependency.

**Storage**: user-chosen preset files (`.dat`, written/read by the engine); harness output
git-ignored.

**Testing**: pytest (engine methods, golden `tests/golden/engine/dialogs_*.jsonl`, harness helpers
`packetcheck.py`, `routemap.py`, `fidelity.py`/`visualdiff.py`, expected dialog values from
`AmpState`); `cargo test` (shell glue where testable); vitest (store reducer, dialogs, matrix,
writer mapping); VM scenarios with screenshots, packet and read-back checks. **Linux only.**

**Target Platform**: Linux desktop (Debian 13 VM, Xvfb, software rendering); macOS and Windows
built by the build-only CI matrix, never run or tested.

**Project Type**: desktop app (Tauri shell + web UI + Python sidecar) on the existing Python
library/CLI.

**Performance Goals**: dialog opens < 300 ms; preset recall redrawn < 2 s; import of a full file
(~360 packets) finishes in the VM in < 10 s with visible progress.

**Constraints**: byte-identical packets via existing builders only; no factory reset, no firmware
update, no CH0 DSP write, no CH0 channel flag except master mute; fidelity 4 px per dialog
baseline; emulator only, in the VM; host builds, one heavy job at a time; public repo (reference
screenshots local-only, own artwork and wording).

**Scale/Scope**: 9 dialogs/menus + 1 matrix view (~120 new elements); 10 new engine methods;
~12 new UI modules; 7 new our-app scenarios + 1 original-app scenario + 1 changed scenario.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution 1.1.0
(amendment on local branch `chore/constitution-1.1.0`, treated as in force; this worktree still
holds the 1.0.0 file, which is not edited here).

| Principle | Status | How |
|---|---|---|
| I. Public repository first | PASS | Reference screenshots and crops only under git-ignored `app/vm/out/` (guarded by `assert_untracked.sh`); reference rects are our numbers; dialog texts in our own wording; all icons our own SVG; the firmware string shown is the emulator's (already public in PROTOCOL.md); final public-repo review task writes `review.md`. |
| II. Neutral wording | PASS | "reverse engineering / discovery / analysis" only. |
| III. Quality gate (Python + app gate) | PASS | Python gate for engine/harness; app gate for `app/` (`cargo fmt/clippy/test`, `npm ci/typecheck/test`); tests offline on Linux; tests first in every phase. |
| IV. Evidence-backed protocol | PASS | No new protocol claims: every method maps to builders documented in PROTOCOL.md; unknown behaviours (bank under Optical/USB, matrix RST, EQ RST dialog) are captured from the original in the VM before use (T006) and recorded; the noise-gate window −100..0 dB is labelled our choice; PROTOCOL.md gets pointers only. |
| V. Safe by default | PASS | CLI unchanged; engine exposes no factory reset, firmware update or raw packet; Factory Reset drawn disabled with no code path; channel-0 guards in every scenario; builders' ranges enforced and the UI clamps first. |
| VI. Emulated hardware only | PASS | All end-to-end runs against the emulator in the VM; the original is driven only against the emulator and never confirms a state-changing dialog; hardware behaviour recorded as unverified. |
| VII. Controlled delivery | PASS | Local commits only; no push, PR, merge or tag; build-only CI keeps building all three platforms (new plugin builds on all); the VM run with screenshots is the owner's merge precondition. |

Post-design re-check (after Phase 1): unchanged, PASS. Deviations in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/003-app-dialogs/
├── plan.md               # this file
├── research.md           # facts carried over, owner decisions, planning decisions
├── data-model.md         # engine shapes, UI state, layout and harness records
├── quickstart.md         # validation guide
├── contracts/
│   ├── engine-api.md     # additive methods for the dialogs
│   ├── dialogs-ui.md     # geometry, behaviour, look of dialogs, menus, matrix
│   └── vm-harness.md     # scripts, scenarios, expectations
├── checklists/requirements.md
├── review.md             # public-repo review result (last task)
└── tasks.md              # /speckit-tasks output
```

### Source Code (repository root)

```text
src/octapro/engine/methods.py          # + 10 methods, eq.reset {all}, progress events, FILE_ERROR
src/octapro/engine/serialize.py        # + ChannelState.routing, sensitivity names
src/octapro/engine/rpc.py              # + FILE_ERROR code
tests/test_engine_dialogs.py           # new
tests/golden/engine/dialogs_writes.jsonl, dialogs_presets.jsonl, dialogs_files.jsonl,
  dialogs_errors.jsonl                 # new (+ hello lines updated in existing golden files)
tests/test_engine_golden.py            # temp-path substitution for dialogs_files
tests/test_vm_packetcheck.py, test_vm_fidelity.py, test_vm_visualdiff.py, test_vm_geom.py,
  test_layout_json.py                  # extended
tests/test_vm_routemap.py, test_vm_expected_dialogs.py   # new
app/engine/smoke_client.py             # + --dialogs mode
app/tauri/src-tauri/Cargo.toml, src/main.rs, capabilities/default.json   # dialog plugin
app/tauri/package.json, package-lock.json                                # @tauri-apps/plugin-dialog
app/tauri/src/store.ts, types.ts, writer.ts, connection.ts, files.ts (new), theme.css
app/tauri/src/views/dialogs/modal.ts, menu.ts, option-menu.ts, sensitivity.ts, noise-gate.ts,
  versions.ts, bridge.ts, presets.ts, eq-reset.ts             # new
app/tauri/src/views/route-matrix.ts    # new
app/tauri/src/views/topbar.ts, eq-table.ts, widgets.ts, assets.ts   # buttons wired, RST opens choice
app/tauri/tests/modal, option-menu, sensitivity, noise-gate, versions, bridge, presets, files,
  eq-reset, route-matrix .test.ts      # new; topbar/eq-table/store tests updated
app/shared/layout.json                 # dialog + matrix elements, baselines, regions, route flags
app/vm/packetcheck.py, check_packets.py, fidelity.py, visualdiff.py, geom.py, run-all.sh,
  routemap.py (new), scenarios/mixer-common.sh
app/vm/scenarios/ref-dialogs.sh, dialog-route.sh, dialog-presets.sh, dialog-bridge.sh,
  dialog-option.sh, dialog-eq-reset.sh, dialog-files.sh, dialogs-fidelity.sh (+ .expect.json)
app/vm/scenarios/mixer-eq.sh (+ .expect.json)   # RST step via the choice
CLAUDE.md (Project Layout section only), PROTOCOL.md (pointer section), app/README.md
```

**Structure Decision**: single repository; Python changes in `src/octapro` + `tests` (Python gate);
app code in the `app/` Cargo workspace and npm project `app/tauri` (app gate); scenarios in
`app/vm/scenarios`. No new top-level folder.

## Phases (implementation order)

1. **Setup and evidence**: rebase onto the latest 002, gates baseline; `routemap.py` (tests first)
   and `ref-dialogs` scenario; re-measure dialog rects from the reference screenshots (T005);
   run the original capture (T006) and record bank / RST / EQ RST results.
2. **Engine additions first** (tests first): ChannelState.routing, ten methods, `eq.reset {all}`,
   progress event, FILE_ERROR, golden transcripts, smoke client, frozen engine rebuilt.
3. **Shared app foundation**: dialog plugin wiring, store/types/writer additions, modal + menu
   framework, layout.json elements/baselines/regions; harness extensions (packetcheck helpers,
   `dump_values`, fidelity/visualdiff per baseline, geom, mixer-common helpers).
4. **Dialog by dialog**, each finished with its VM scenario and screenshots: Route matrix (US1),
   Save/Load presets (US2), Bridge (US3), Option menu and its dialogs (US4), EQ RST choice (US5,
   plus `mixer-eq` update), Export/Import (US6).
5. **Polish**: `dialogs-fidelity` (US7), full `run-all.sh`, final gates, docs sync (CLAUDE.md
   Project Layout, PROTOCOL.md pointers, app/README.md), public-repo review (`review.md`).

## Follow-up features (NOT in this feature)

- F-020 **Settings / preferences**: UI language (English / Ukrainian texts written by us),
  transport and device persisted, start-up behaviour, remembered file folder.
- F-021 **BLE in the app** (v2): engine already supports BLE in the CLI; device selector entry.
- F-022 **Installers and signing**: udev rule in `.deb`/AppImage, Gatekeeper/SmartScreen notes,
  signing/notarisation (owner budget decision).
- F-023 **Windows/macOS HID transport and testing**: Windows `hid.dll` backend, macOS USB access
  from the bundle, tests on those runners.
- F-024 **Firmware**: read-only firmware/update research stays in docs; any update path in the app
  only after the SPI flash is read and the owner decides (dangerous; not planned).
- F-025 **Real-hardware verification**: the owner runs the app on the real amp; record results for
  routing, bridge, presets, sensitivity, noise gate, import (currently emulator-only).
- F-026 **Readback research**: bridge/link tables, sensitivity, gate on/off, EQ bypass (candidate
  CH0 block `[31:94]`), `.sce` preset files.

## Waits for the owner

1. **Approval gate**: nothing is pushed, no PR opened, nothing merged or tagged until the owner has
   used the app (or seen it) and reviewed the VM run (`summary.md`, screenshots, fidelity per
   dialog) and approves.
2. **Constitution 1.1.0** lives on a local branch; merging it is the owner's step.
3. **Real hardware**: routing, bridge, presets, sensitivity, noise gate and import are verified
   only against the emulator.
4. **Noise gate**: the dialog is included because the original exposes it, although the manual
   calls it a factory setting; the owner may ask to hide it.
5. **Reference screenshots** stay local; the owner may view them next to ours.

## Complexity Tracking

| Violation / deviation | Why needed | Simpler alternative rejected because |
|---|---|---|
| New dependency `tauri-plugin-dialog` (crate + npm) | System file dialogs like the original's Export/Import | Own HTML file browser is a lot of code and not the system dialog |
| Composite engine methods (`bridge.set`, `preset.recall`, `preset.import`) | Keep the original's multi-packet sequences atomic and identical to the CLI | Client-side sequences split the sequence across round trips and complicate failure reporting |
| Noise-gate threshold window −100..0 dB chosen by us | Constitution V needs a range; the vendor range is unknown | No range would let any float through to a factory setting |
| Factory Reset / Ukrainian drawn but disabled | Keeps the original's menu layout | Hiding them changes the menu; implementing reset is forbidden |
| Save/Load dialogs close after an M click (our choice) | Original behaviour unobservable without confirming a state-changing dialog | Confirming in the original is forbidden by the owner |
| Possible test-only `OCTAPRO_FILE_PICK` override | Only if the GTK chooser cannot be driven under Xvfb (research C7) | Skipping the file scenario would leave US6 untested |
