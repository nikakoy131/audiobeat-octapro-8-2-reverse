# Implementation Plan: Cross-platform desktop app foundation + EQ-graph prototype

> **Historical (superseded by features 002 and 003).** This document describes the foundation
> prototype. The Slint prototype and the crates and web files built only for it (`crates/eq-math`,
> `proto-slint`, `shell-connect`, `eq-web`, `metrics-web`, `src/eq-graph.ts`) were removed or
> replaced; the current window, engine methods and dialogs are specified in
> `specs/002-main-mixer-screen/` and `specs/003-app-dialogs/`. Read it as decision history.

**Branch**: `001-desktop-app-foundation` | **Date**: 2026-12-10 (revised after owner corrections) | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-desktop-app-foundation/spec.md`

## Summary

Lay the foundation for a fast, small desktop app that clones the original vendor app's UI. The
app is **built for Linux, macOS and Windows but tested on Linux only**. Per the owner's
decisions: the existing Python core runs as a packaged **sidecar engine** behind a versioned
**JSON-RPC 2.0 line protocol over stdio**; a new **Linux HID-layer transport (hidraw)** makes the
emulated amp in the existing VM reachable; a **Tauri 2 shell** hosts a **web (TypeScript + canvas)
EQ-graph prototype**, and the same EQ graph is built as a **Slint native prototype**; both share a
Rust `engine-client` crate (spawn, RPC, restart-once, coalescing EQ writer). A **thin harness**
over the existing QEMU VM (a) runs our app against `scripts/uhid_shim.py` on Xvfb with xdotool,
screenshots and packet checks via `scripts/diff_app_capture.py`, and (b) runs the **original
vendor app under wine** to capture a local-only screenshot **UI reference** with a words-only
analysis that drives the UI contract. A **build-only CI matrix** (ubuntu, macos, windows) compiles
and bundles the shell, both prototypes and the engine with the frameworks' standard steps. The
feature ends with a measured **decision report**. Details: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.11 (core, engine, harness helpers); Rust stable (≥ 1.85, edition
2021) for `app/` crates, Tauri backend and Slint prototype; TypeScript 5.x (web UI); bash
(harness); GitHub Actions YAML (build-only matrix).

**Primary Dependencies**: existing `octapro` package (pyusb, typer, rich); stdlib `fcntl`, `json`
for the new transport/engine (no new runtime Python deps); PyInstaller 6.x (`freeze` dependency
group); Tauri 2.13 (`tauri`, `tauri-build`), Vite + vitest; Slint 1.19 (`renderer-software`,
winit backend); `serde`, `serde_json`, `thiserror` in Rust crates; `tauri-apps/tauri-action`,
`astral-sh/setup-uv`, `actions/setup-node`, `dtolnay/rust-toolchain` in CI.

**Storage**: per-user JSON config (existing `octapro.config`); harness output files (git-ignored).

**Testing**: pytest (offline, existing gate) incl. JSON-RPC golden transcripts
`tests/golden/engine/*.jsonl`, curve golden vectors and a workflow-structure test; `cargo test`
(engine-client against a scripted fake engine, eq-math against `app/shared/golden/eq_curve.json`);
vitest (TS eq-math, layout mapping, hit-testing); `actionlint`; end-to-end scenarios in the VM.
**All tests and scenarios run on Linux only.**

**Target Platform**: built for Linux, macOS, Windows; run, tested and measured on Linux (the
existing Debian 13 VM, X11/Xvfb).

**Project Type**: desktop app (shell + sidecar) on top of an existing Python library/CLI.

**Performance Goals**: engine first reply < 1 s and < 40 MB on disk; prototype ready < 3 s;
≥ 30 fps while dragging; release→packet ≤ 100 ms; idle CPU < 3 % of one core (spec SC-002..005).

**Constraints**: hardware not connected (emulator only, inside the existing VM, never on the
host); VM reused as is (no provisioning of image, wine or shim); 4-core host, one heavy job at a
time; public repo (no personal data, no vendor material — original-app screenshots stay local);
USB stays the default transport; no hard platform-specific work for macOS/Windows.

**Scale/Scope**: 1 new Linux transport + 1 fake transport, 1 engine package (~15 methods),
2 Rust library crates, 2 UI prototypes, ~11 harness scripts, 9 scenarios (incl. the original-app
walk), 1 build-only workflow, 1 UI reference analysis, 1 decision report.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | How |
|---|---|---|
| I. Public repository first | PASS | Harness reads VM paths/hosts from env with local defaults; no IPs, home paths or keys in code; `vendor/` never added; **original-app screenshots stay in git-ignored `app/vm/out/ui-reference/`** with `assert_untracked.sh` guarding it; `ui-reference.md` is words only; UI drawn by us; research.md stripped of personal data. |
| II. Neutral wording | PASS | Only "reverse engineering / discovery / analysis" used. |
| III. Quality gate | PASS | All new Python code under `src/` + `tests/` is in the existing ruff/mypy/pytest gate, tests offline. Rust/TS code is outside the constitution's gate; this plan adds `app/vm/check.sh` and proposes an amendment (below). |
| IV. Evidence-backed protocol | PASS | No new protocol claims; the engine only calls existing builders/parsers; every our-app scenario runs the differential check. hidraw framing comes from the shim + report descriptor (emulator-verified). Docs (README, PROTOCOL.md transport note, CLAUDE.md project layout, `app/README.md`) updated in the same change (T071). |
| V. Safe-by-default CLI | PASS | CLI defaults unchanged; engine exposes no CH0 DSP/flag write; builders' ranges enforced. The original-app walk cancels every state-changing dialog. |
| VI. Emulated hardware only | PASS | Shim only in the existing VM; macOS/Windows builds are never run against hardware or tested; recorded as unverified. |
| VII. Controlled delivery | PASS | Local commits only. The new build-only workflow first runs on the first push the owner approves; existing `ci.yml` unchanged. |

Post-design re-check (after Phase 1): unchanged, PASS. Deviations are listed in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/001-desktop-app-foundation/
├── plan.md               # this file
├── research.md           # discovery facts + owner decisions/corrections + planning decisions
├── data-model.md         # engine states, JSON shapes, harness records
├── quickstart.md         # validation guide
├── contracts/
│   ├── engine-api.md     # JSON-RPC 2.0 sidecar API (api_version 1)
│   ├── eq-graph-ui.md    # shared geometry/behaviour/look of both prototypes
│   └── vm-harness.md     # harness scripts, scenarios, output layout
├── checklists/requirements.md
├── tasks.md
├── ui-reference.md       # produced during implementation (words-only analysis of the original UI)
└── decision-report.md    # produced during implementation
```

### Source Code (repository root)

```text
.github/workflows/
└── app-build.yml                 # NEW: build-only matrix ubuntu/macos/windows (no tests)
src/octapro/
├── config.py                     # + "hid" kind
├── cli.py                        # --transport usb|ble|hid (+ hidden fake), config set-transport hid
├── protocol/response.py          # NEW: reference EQ/crossover magnitude maths (golden source)
├── transport/
│   ├── __init__.py               # factory: + hid, fake
│   ├── oshid.py                  # NEW: HidLayerTransport + HidBackend protocol + backend pick
│   ├── oshid_linux.py            # NEW: hidraw backend (sysfs match, write, HIDIOCGINPUT)
│   ├── fake.py                   # NEW: in-memory amp (engine/dev/test only)
│   └── fake_device.json          # NEW: fixture generated from docs/replay_table.json
└── engine/                       # NEW: sidecar (__init__, __main__, rpc, methods, serialize, poller)
tests/
├── test_transport_oshid.py, test_transport_oshid_linux.py, test_transport_fake.py
├── test_config.py, test_transport_factory.py (extended)
├── test_engine_rpc.py, test_engine_methods.py, test_engine_poller.py, test_engine_golden.py
├── test_engine_smoke_client.py, test_engine_measure.py, test_response_curve.py
├── test_vm_geom.py, test_vm_packetcheck.py, test_vm_pixel.py, test_vm_procstat.py,
│   test_vm_report.py, test_vm_walk.py, test_app_build_workflow.py
└── golden/engine/*.jsonl
scripts/
├── uhid_shim.py                  # + --ms-timestamps option
├── gen_fake_device.py            # NEW: replay_table.json → fake_device.json
└── gen_eq_golden.py              # NEW: response.py → app/shared/golden/eq_curve.json
app/
├── README.md, Cargo.toml, Cargo.lock, rust-toolchain.toml
├── shared/layout.json, shared/golden/eq_curve.json
├── crates/engine-client/, crates/eq-math/
├── engine/ octapro-engine.spec, build.sh, smoke_client.py, measure.py
├── tauri/ (prototype A: package.json, package-lock.json, src/, tests/, src-tauri/ with
│          tauri.conf.json bundle targets for all three OSes, our own icons)
├── proto-slint/ (prototype B)
└── vm/ vm.sh sync.sh doctor.sh build.sh check.sh run-scenario.sh run-all.sh measure.sh act.sh
        assert_untracked.sh geom.py pixel.py procstat.py packetcheck.py check_packets.py
        report.py walk.py ref/walk.json scenarios/ out/ (git-ignored)
```

**Structure Decision**: single repository; Python changes stay in `src/octapro` (covered by the
existing gate and CI); app code under `app/` as one Cargo workspace plus the npm project in
`app/tauri/`; one new build-only workflow. `.gitignore` gains `app/vm/out/`, `app/target/`,
`app/**/node_modules/`, `app/tauri/dist/`, `app/engine/build/`, `app/engine/dist/`. Lockfiles
`app/Cargo.lock` and `app/tauri/package-lock.json` are committed.

## Phases (implementation order — Python first, harness early)

1. **Setup**: ignore rules, `app/` skeleton, `freeze` group, initial `app/shared/layout.json`.
2. **Harness core over the existing VM (early)**: `vm.sh`, `sync.sh`, `doctor.sh`,
   `run-scenario.sh`, `act.sh`, `assert_untracked.sh`, `geom.py`, `pixel.py`, `procstat.py`,
   packet check + offline tests, shim `--ms-timestamps`.
3. **Linux hidraw transport (US2)** → `smoke-cli` passes in the VM (US6).
4. **Original-app UI reference (US8)**: `ref-original` walk under wine, `ui-reference.md`,
   layout contract updated.
5. **Fake transport + engine (US1)** with golden transcripts.
6. **Packaged engine (US3)**: Linux build + measurement + `engine-linux` scenario.
7. **Response-curve reference + golden vectors**.
8. **Rust `engine-client` + `eq-math`**, **Tauri shell (US4)** + `shell-connect`.
9. **EQ graph prototype A (web) and B (Slint) (US5)** + `eq-web`/`eq-slint`.
10. **Build-only CI matrix** (macOS/Windows/Linux build, no tests).
11. **Metrics + decision report (US7)**, full run, docs, final gates.

## Follow-up features (NOT in this feature)

- F-002 Full UI screens in the chosen UI technology (channel strips, crossover with draggable
  HPF/LPF, EQ grid, routing matrix, delay panel, source panels, presets + `.dat`, bridge/link,
  options menu, language), guided by `ui-reference.md`.
- F-003 Installers polish: udev rule in `.deb`/AppImage helper, unsigned-build README notes
  (Gatekeeper/SmartScreen workarounds), sidecar placement checks inside the macOS `.app`.
- F-004 Signing/notarisation (Apple Developer, Windows code signing) — owner budget decision.
- F-005 **Windows HID-layer transport** (`oshid_windows.py`, ctypes `setupapi.dll`/`hid.dll`,
  `HidD_SetOutputReport`/`HidD_GetInputReport`, 257-byte buffers, caps usage page `0xFF00` or
  `mi_04`; never WinUSB/Zadig), Windows config path `%APPDATA%\octapro\config.json`, and Windows
  testing (needs a Windows test environment and finally the owner's real hardware).
- F-006 **macOS** run/test: USB access from the bundled app, permission plumbing (and
  `NSBluetoothAlwaysUsageDescription` for v2 BLE), first real-hardware run by the owner.
- F-007 Tests on macOS/Windows CI runners (after F-005/F-006).
- F-008 BLE in the app (v2); firmware-update screen (not planned for v1).
- F-009 Optional Rust port of the protocol core (golden vectors from the Python tests).

## Waits for the owner

1. **Approval gate**: nothing is pushed, no PR opened, nothing merged until the owner has seen the
   full VM run (`summary.md`, screenshots of `eq-web`, `eq-slint`, `shell-connect`) and the
   decision report, and approves. The build-only workflow first runs on that push.
2. **UI technology decision** from `decision-report.md` (web vs Slint).
3. **VM network**: `doctor.sh --install` may need to download Rust, Node, WebKitGTK dev packages
   and Python packages inside the guest. If the VM has no network, the owner must enable it.
4. **Original-app reference stays local**: the owner may look at
   `app/vm/out/ui-reference/<run_id>/`; it is never committed or published.
5. **Proposed constitution amendment** (MINOR bump 1.0.0 → 1.1.0, not applied here; apply via a
   PR that also updates the CLAUDE.md Autoflow table):

   > **III. Quality Gate Before Push** — replace the section body with:
   > `uv run ruff check src tests`, `uv run mypy src` and `uv run pytest` MUST all be clean before
   > any push. When a change touches `app/`, the app gate MUST also be clean: `cargo fmt --check`,
   > `cargo clippy --workspace -- -D warnings` and `cargo test --workspace` in `app/`, and
   > `npm ci && npm run typecheck && npm test` in each npm project under `app/`. Tests MUST be
   > offline and need no device, and run on Linux. Toolchain: Python 3.11, `uv`, line length 100;
   > Rust stable; Node LTS. New behaviour MUST come with a test.
   >
   > **VII. Controlled Delivery** — replace "with CI (GitHub Actions, ubuntu + macOS) green" with
   > "with CI green: the test workflow (GitHub Actions, ubuntu + macOS, Python gate) and the
   > build-only app workflow (ubuntu, macOS, Windows), whose macOS and Windows jobs only compile
   > and package the app and do not run tests".
   >
   > **Additional Constraints** — replace the Transports bullet with:
   > Transports: USB HID control transfers (interface 4) via libusb/pyusb on Linux and macOS, the
   > Linux HID layer (hidraw; used with the emulator), and Bluetooth LE (`bleak`, lazy import);
   > all MUST carry the identical protocol. The desktop app under `app/` MUST NOT duplicate
   > packet layouts; it talks to the Python core through the versioned engine API. App changes
   > are tested on Linux only and MUST pass a VM end-to-end run on the emulator with screenshots
   > before merge. Screenshots of the original vendor app are proprietary reference material:
   > local-only, never committed.

   CLAUDE.md Autoflow "Repos" table, same PR: check column adds `app/vm/check.sh` (runs in the
   VM); CI column becomes "yes (tests: ubuntu + macOS, py3.11/3.12; app build-only: ubuntu,
   macOS, Windows)".
6. **CLAUDE.md Autoflow section** and the constitution are not edited by the implement agent; it
   only updates the descriptive "Project Layout"/transport lines (T071).

## Complexity Tracking

| Violation / deviation | Why needed | Simpler alternative rejected because |
|---|---|---|
| Rust/TS code without a constitution-defined gate | Owner chose Tauri + Slint prototypes | Waiting for the amendment would block the decision prototype; `app/vm/check.sh` enforces equivalent checks meanwhile |
| Engine writes without `--commit` | A live UI must write immediately | A per-write confirmation defeats the app; CLI safety is unchanged; ranges and CH0 rules still enforced |
| Two UI prototypes of the same screen | Owner wants a measured choice | Picking one without data contradicts decision 3 |
| `fake` transport in product code | Engine golden tests and off-VM UI work need a device stand-in inside the frozen engine | A tests-only fake cannot be used by the packaged engine |
| Build-only macOS/Windows jobs that are never tested | Owner wants all-platform builds now, testing on Linux only | Testing there needs the hard follow-ups (F-005..F-007) |
| Bash harness scripts without unit tests | They only drive QEMU/ssh/xdotool | Pure-logic helpers are unit-tested; scripts are exercised by every scenario incl. `harness-selftest` |
