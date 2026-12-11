# Implementation Plan: Main mixer window of the desktop app

**Branch**: `002-main-mixer-screen` | **Date**: 2026-12-11 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-main-mixer-screen/spec.md`

## Summary

Turn the 001 EQ-graph prototype (Tauri 2 + web UI + Python sidecar engine) into a usable app
whose single 1200 × 700 window copies the original vendor app's main window: top bar (connection,
device, high/low source; Route/Option/Bridge/Save/Call inactive), EQ section (graph with
per-channel overlays, Num/Q/Gain/Freq table, 31 sliders, Pass, RST), HPF/LPF panels, ten channel
strips plus Main, link row, and the car/delay panel with MS/CM/IN. The engine API grows
additively (api_version stays 1) with nine methods, each mapped to an existing builder and covered
by golden transcripts. The web UI gets a pure store + views + a generic coalescing writer. Every
user story gets a VM scenario with screenshots and exact packet expectations; a fidelity check
compares named element rectangles with the original's reference screenshots (4 px). The Slint
prototype is removed. Details: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.11 (engine additions, harness helpers); Rust stable (Tauri shell,
`engine-client`); TypeScript 5.x (web UI); bash (scenarios).

**Primary Dependencies**: existing `octapro` package; Tauri 2 (`tauri`, `tauri-build`,
`@tauri-apps/api`, `@tauri-apps/cli`), Vite, vitest; `serde`, `serde_json` in Rust. No new
runtime dependency (Python, npm or crates).

**Storage**: none new (per-user transport config as before; harness output git-ignored).

**Testing**: pytest (engine methods, golden transcripts `tests/golden/engine/mixer_*.jsonl`,
fake transport, harness helpers `fidelity.py`, `packetcheck.py`, `expected_values.py`, `crop.py`);
`cargo test` (generic coalescer, Tauri command glue where testable); vitest (store reducer,
writer mapping, scales, formats/unit conversion, link and solo logic, graph geometry incl. arrow
positions, layout dump); VM scenarios with screenshots and packet checks. **Linux only.**

**Target Platform**: Linux desktop (tested in the existing Debian 13 VM on Xvfb, X11, software
rendering); macOS and Windows built by the build-only CI matrix, never run or tested.

**Project Type**: desktop app (Tauri shell + web UI + Python sidecar) on top of the existing
Python library/CLI.

**Performance Goals**: fully populated window < 3 s after launch; ≥ 30 updates/s while dragging;
released value at the amp ≤ 100 ms; idle CPU < 3 % of one core (SC-003..SC-005).

**Constraints**: window 1200 × 700 fixed; fidelity tolerance 4 px; byte-identical packets via
existing builders only; no CH0 DSP write or channel flag (except master mute selector `0x0d`);
emulator only, inside the VM; builds on the host, one heavy job at a time (4 cores); public repo
(no vendor material, reference screenshots local-only); Linux bundle (deb + engine) < 60 MB.

**Scale/Scope**: ~60 controls in one window; 9 new engine methods; ~12 UI modules; 8 new
scenarios (+1 original-app scenario); 2 new harness helpers + 1 values helper; Slint removal.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution 1.1.0
(amendment on a local branch, treated as in force).

| Principle | Status | How |
|---|---|---|
| I. Public repository first | PASS | Original-app screenshots, crops, side-by-side/blend images stay in git-ignored `app/vm/out/`, guarded by `assert_untracked.sh`; reference rectangles are our own numbers; all assets are our own inline SVG; no personal data, VM paths only via env; final public-repo review task (T067). |
| II. Neutral wording | PASS | "reverse engineering / discovery / analysis" only. |
| III. Quality gate (Python + app gate) | PASS | Python gate for engine/harness code; app gate (`cargo fmt/clippy/test`, `npm ci/typecheck/test`) for `app/`; tests offline, Linux; every new behaviour has a test (tests first in each phase). |
| IV. Evidence-backed protocol | PASS | No new protocol claims; every method maps to an existing builder; car-marker mapping and inch factor come from an original-app capture (T011) before use; unverified readbacks are listed, not guessed; PROTOCOL.md gets pointers only (T066). |
| V. Safe by default | PASS | CLI unchanged; engine exposes no factory reset, preset, routing, bridge, sensitivity, noise gate or raw-packet method; channel 0 only for master volume/mute; builders' ranges enforced and UI clamps first. |
| VI. Emulated hardware only | PASS | All end-to-end runs against the emulator in the VM; hardware behaviour recorded as unverified. |
| VII. Controlled delivery | PASS | Local commits only; no push, PR, merge or tag; build-only CI matrix keeps building Linux/macOS/Windows (Slint job removed). VM end-to-end run with screenshots is the merge precondition (owner). |

Post-design re-check (after Phase 1): unchanged, PASS. See Complexity Tracking for deviations.

## Project Structure

### Documentation (this feature)

```text
specs/002-main-mixer-screen/
├── plan.md               # this file
├── research.md           # facts carried over, owner decisions, planning decisions
├── data-model.md         # engine shapes, UI store, layout and harness records
├── quickstart.md         # validation guide
├── contracts/
│   ├── engine-api.md     # api_version 1 + nine additive methods
│   ├── mixer-ui.md       # window geometry (element list), graph and interaction rules, look
│   └── vm-harness.md     # scripts, scenarios, expectations, fidelity output
├── checklists/requirements.md
└── tasks.md              # /speckit-tasks output
```

### Source Code (repository root)

```text
src/octapro/
├── engine/methods.py            # + 9 methods (C4), hello lists them
├── engine/serialize.py          # + enum names (speaker type, sources, unit)
└── transport/fake.py            # + delay/speaker-type patching, global writes accepted (C5)
tests/
├── test_engine_methods.py, test_engine_golden.py, test_transport_fake.py   (extended)
├── golden/engine/mixer_writes.jsonl, mixer_solo.jsonl, mixer_errors.jsonl, mixer_read_all.jsonl
│   (+ hello_connect_read.jsonl updated for the longer method list)
├── test_vm_fidelity.py, test_vm_crop.py, test_vm_expected_values.py,
│   test_vm_delaymap.py, test_layout_json.py                                  (new)
├── test_vm_packetcheck.py, test_vm_geom.py, test_engine_smoke_client.py,
│   test_vm_metrics*.py                                                       (extended)
└── test_app_build_workflow.py                                                (Slint assertion removed)
app/
├── Cargo.toml, Cargo.lock                       # members: engine-client, tauri/src-tauri
├── crates/engine-client/src/coalesce.rs, lib.rs  # generic keyed coalescing writer (C6)
├── shared/layout.json                            # version 3 (1200×700, elements + ref rects)
├── tauri/
│   ├── index.html, src/main.ts, src/theme.css
│   ├── src/store.ts, writer.ts, connection.ts, format.ts, scales.ts, layout.ts,
│   │   layout-dump.ts, engine.ts, eq-math.ts, metrics.ts
│   ├── src/views/topbar.ts, eq-graph.ts, eq-table.ts, eq-sliders.ts, xover.ts, strips.ts,
│   │   main-strip.ts, link-row.ts, car.ts, dropdown.ts, assets.ts
│   ├── tests/format, scales, store, writer, connection, layout, dropdown, assets, topbar,
│   │   display, strips, eq-graph, eq-table, eq-sliders, xover, sources, car, link-row .test.ts
│   └── src-tauri/src/main.rs, tauri.conf.json   # 1200×700, title "OctaPro 8.2", write_coalesced
├── engine/smoke_client.py                        # + --mixer mode
├── vm/geom.py, packetcheck.py, check_packets.py, fidelity.py, crop.py, expected_values.py,
│   delaymap.py, build.sh, push-artifacts.sh, measure.sh, run-all.sh, doctor.sh
└── vm/scenarios/mixer-common.sh, mixer-*.sh + .expect.json, metrics-app.sh, ref-delay-map.sh
specs/002-main-mixer-screen/review.md             # public-repo review result (T067)
REMOVED: app/proto-slint/, app/crates/eq-math/, app/vm/scenarios/eq-slint.sh, metrics-slint.sh,
         eq-web.sh, eq-common.sh, eq.expect.json, metrics-web.sh, metrics-common.sh,
         shell-connect.sh (+ its expect file; folded into mixer-connect),
         app/tauri/src/graph-view.ts, eq-graph.ts, badge.ts (moved into views/)
.github/workflows/app-build.yml                  # Slint steps removed
CLAUDE.md (Project Layout section only), app/README.md, PROTOCOL.md (pointer only)
```

**Structure Decision**: single repository; Python changes in `src/octapro` + `tests` (Python
gate); app code in the `app/` Cargo workspace and the npm project `app/tauri` (app gate);
scenarios in `app/vm/scenarios`. No new top-level folder.

## Phases (implementation order)

1. **Setup**: worktree check, Slint removal (C15) so later builds are lighter, `layout.json` v3
   skeleton, reference re-measure (T010) and car-marker mapping capture in the original (T011).
2. **Engine API additions first** (tests first): fake transport, nine methods, golden transcripts,
   contract `engine-api.md` copied to the code docs; frozen engine rebuilt.
3. **Shared app foundation**: generic coalescer (Rust), Tauri commands, store, writer, scales,
   formats, layout loader and dump, window 1200×700, connection lifecycle; harness extensions
   (geom v3, `builder_packets`, `count_cmd`, `expected_values.py`, `fidelity.py`, `crop.py`).
4. **UI components one by one**, each finished with its VM scenario and screenshots: top bar +
   connection (US1, `mixer-connect`), strips + Main (US2, `mixer-strips`), EQ graph/table/sliders
   /Pass/RST (US3, `mixer-eq`), HPF/LPF (US4, `mixer-xover`), sources + car panel (US5,
   `mixer-source-delay`), link row (US6, `mixer-link`).
5. **Polish**: full-window fidelity comparison (US7, `mixer-fidelity`), metrics, full run with
   summary, docs sync (CLAUDE.md layout, app/README.md, PROTOCOL.md pointers), public-repo review.

## Follow-up features (NOT in this feature)

- F-010 **Dialogs**: Route matrix (routing write already in the CLI), Option menu (language,
  factory reset with confirmation, sensitivity, noise gate, versions), Bridge dialog, Save/Call
  presets (M1–M6, `.dat` export/import), the link dialog behind "Link>>"; PEQ/GEQ switch once GEQ
  behaviour is understood.
- F-011 **Settings**: transport/device choice persisted, language, start-up behaviour.
- F-012 **Readback research**: decode EQ bypass, master mute, high source, link/bridge tables
  (candidate: CH0 block `[31:94]`) and delay unit from captures, then show them on connect.
- F-013 **BLE in the app** (v2): engine already supports BLE in the CLI; UI device selector entry.
- F-014 **Installers and signing**: udev rule in `.deb`/AppImage, Gatekeeper/SmartScreen notes,
  signing/notarisation (owner budget decision).
- F-015 **Windows/macOS HID transport and testing**: Windows `hid.dll` backend, macOS USB access
  from the bundle, tests on those runners, first real-hardware run by the owner.
- F-016 **Packaging polish**: bundle size trimming, icons, about dialog, crash reporting to a local
  log, resizable/scaled layout.

## Waits for the owner

1. **Approval gate**: nothing is pushed, no PR opened, nothing merged or tagged until the owner
   has used the app (or seen it) and reviewed the VM run (`summary.md`, screenshots, fidelity
   side-by-side) and approves.
2. **Constitution 1.1.0** lives on a local branch; merging it (with the CLAUDE.md Autoflow table
   update) is the owner's step, not part of this feature.
3. **Real hardware**: every control is verified only against the emulator; the owner's first run
   on the real amp is recorded as pending.
4. **Reference screenshots**: the original app's screenshots stay local; the owner may view them
   next to ours (`side-by-side.png`); they are never published.

## Complexity Tracking

| Violation / deviation | Why needed | Simpler alternative rejected because |
|---|---|---|
| Value formats duplicated in `expected_values.py` (Python) and `format.ts` (TS) | `mixer-connect` must check displayed texts against the emulator's data independently of the UI code | Asking the UI for its own expected values would test nothing |
| OS window decorations instead of the original's frameless chrome (deliberate difference D1) | Custom window buttons need platform code for no user value | Frameless window: drag regions and snapping per OS |
| Session-only states (EQ bypass, master mute, high source, links, delay unit) | Their readback is not decoded (no evidence) | Guessing offsets would break constitution IV |
| Engine writes without a per-write confirmation | A live mixer must write immediately | CLI safety (`--commit`) unchanged; ranges and CH0 rules enforced in builders and engine |
| Bash scenarios without unit tests | They only drive xdotool in the VM | Pure helpers (`fidelity.py`, `packetcheck.py`, `geom.py`, `expected_values.py`, `crop.py`) are unit-tested |
