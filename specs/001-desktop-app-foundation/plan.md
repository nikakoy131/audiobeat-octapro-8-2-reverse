# Implementation Plan: Cross-platform desktop app foundation + EQ-graph prototype

**Branch**: `001-desktop-app-foundation` | **Date**: 2026-12-10 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-desktop-app-foundation/spec.md`

## Summary

Lay the foundation for a fast, small desktop app that clones the original vendor app's UI on
macOS, Linux and Windows. Per the owner's decisions: the existing Python core runs as a packaged
**sidecar engine** behind a versioned **JSON-RPC 2.0 line protocol over stdio**; a new
**HID-layer transport** (Linux hidraw + Windows `hid.dll` via ctypes) makes the emulated amp in the
VM reachable and prepares Windows; a **Tauri 2 shell** hosts a **web (TypeScript + canvas) EQ-graph
prototype**, and the same EQ graph is built as a **Slint native prototype**; both share a Rust
`engine-client` crate (spawn, RPC, restart-once, coalescing EQ writer). An automated **VM harness**
builds and runs everything inside the local QEMU VM against `scripts/uhid_shim.py` on Xvfb, drives
it with xdotool, captures screenshots and checks packets with `scripts/diff_app_capture.py`.
The feature ends with a measured **decision report** (size, start time, RAM, CPU, fps,
screenshots) for the owner. Details: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.11 (core, engine, harness helpers); Rust stable (≥ 1.85, edition
2021) for `app/` crates, Tauri backend and Slint prototype; TypeScript 5.x (web UI); bash (harness).

**Primary Dependencies**: existing `octapro` package (pyusb, typer, rich); stdlib `ctypes`,
`fcntl`, `json` for the new transport/engine (no new runtime Python deps); PyInstaller 6.x
(`freeze` dependency group); Tauri 2.13 (`tauri`, `tauri-build`), Vite + vitest; Slint 1.19
(`renderer-software`, winit backend); `serde`, `serde_json`, `thiserror` in Rust crates.

**Storage**: per-user JSON config (existing `octapro.config`, Windows path added); harness output
files (git-ignored).

**Testing**: pytest (offline, existing gate) incl. JSON-RPC golden transcripts
`tests/golden/engine/*.jsonl` and curve golden vectors; `cargo test` (engine-client against a
scripted fake engine, eq-math against `app/shared/golden/eq_curve.json`); vitest (TS eq-math,
layout mapping, hit-testing); end-to-end scenarios in the VM (harness).

**Target Platform**: Linux (built, run and measured in the Debian 13 VM, X11/Xvfb); Windows
engine (built and run under wine in the VM); macOS (build steps documented only).

**Project Type**: desktop app (shell + sidecar) on top of an existing Python library/CLI.

**Performance Goals**: engine first reply < 1 s and < 40 MB on disk; prototype ready < 3 s;
≥ 30 fps while dragging; release→packet ≤ 100 ms; idle CPU < 3 % of one core (spec SC-002..005).

**Constraints**: hardware not connected (emulator only, inside the VM, never on the host);
4-core host, one heavy job at a time (VM 2 vCPU / 4 GiB); public repo (no personal data, no
vendor material); no driver replacement on Windows; USB stays the default transport.

**Scale/Scope**: 1 new Python transport (2 OS backends) + 1 fake transport, 1 engine package
(~15 methods), 2 Rust library crates, 2 UI prototypes, ~10 harness scripts, 8 scenarios,
1 decision report.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | How |
|---|---|---|
| I. Public repository first | PASS | Harness reads VM paths/hosts from env with local defaults; no IPs, home paths or keys in code; `vendor/` never added; screenshots/logs in git-ignored `app/vm/out/`; UI drawn by us, described in words; research.md stripped of personal data. |
| II. Neutral wording | PASS | Only "reverse engineering / discovery / analysis" used. |
| III. Quality gate | PASS | All new Python code under `src/` + `tests/` is in the existing ruff/mypy/pytest gate, tests offline (fake backends, fake transport, golden files). Rust/TS code is outside the constitution's gate; this plan adds its own checks (`app/vm/check.sh`) and proposes an amendment (below). |
| IV. Evidence-backed protocol | PASS | No new protocol claims; the engine only calls existing builders/parsers; every scenario runs the differential check. Unknown bytes keep going through `warn_unknown`. HID-layer framing facts come from the shim + report descriptor (emulator-verified in the VM). Docs (README "Transports", `app/README.md`) updated in the same change. |
| V. Safe-by-default CLI | PASS | CLI defaults unchanged (`--transport hid` only selects the link; writes stay dry-run by default). Engine exposes no CH0 DSP/flag write; builders' ranges enforced (`OUT_OF_RANGE`). Engine writes are deliberate API calls from the UI; `dry_run` exists for tests. |
| VI. Emulated hardware only | PASS | Harness refuses to run on the host; shim only in the VM; Windows hid.dll path recorded as unverified on real hardware. |
| VII. Controlled delivery | PASS | Local commits only; no push/PR/tag without the owner's approval after full VM testing with screenshots. |

Post-design re-check (after Phase 1): unchanged, PASS. Note on V: the engine API intentionally
has no `--commit` gate (an app needs live writes); this does not weaken the CLI and is justified
in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/001-desktop-app-foundation/
├── plan.md               # this file
├── research.md           # discovery facts + owner decisions + planning decisions
├── data-model.md         # engine states, JSON shapes, harness records
├── quickstart.md         # validation guide
├── contracts/
│   ├── engine-api.md     # JSON-RPC 2.0 sidecar API (api_version 1)
│   ├── eq-graph-ui.md    # shared geometry/behaviour/look of both prototypes
│   └── vm-harness.md     # harness scripts, scenarios, output layout
├── checklists/requirements.md
├── tasks.md              # /speckit-tasks
└── decision-report.md    # produced during implementation
```

### Source Code (repository root)

```text
src/octapro/
├── config.py                     # + "hid" kind, Windows config path
├── cli.py                        # --transport usb|ble|hid (+ hidden fake), config set-transport hid
├── protocol/response.py          # NEW: reference EQ/crossover magnitude maths (golden source)
├── transport/
│   ├── __init__.py               # factory: + hid, fake
│   ├── oshid.py                  # NEW: HidLayerTransport + HidBackend protocol + backend pick
│   ├── oshid_linux.py            # NEW: hidraw backend (sysfs match, write, HIDIOCGINPUT)
│   ├── oshid_windows.py          # NEW: setupapi/hid.dll ctypes backend
│   ├── fake.py                   # NEW: in-memory amp (engine/dev/test only)
│   └── fake_device.json          # NEW: fixture generated from docs/replay_table.json
└── engine/                       # NEW: sidecar
    ├── __init__.py
    ├── __main__.py               # main(): stdio loop, args, logging to stderr
    ├── rpc.py                    # framing, validation, error mapping, writer lock
    ├── methods.py                # method table → builders/parsers/transport
    ├── serialize.py              # ChannelBlock/MasterBlock → JSON shapes
    └── poller.py                 # keepalive + knob/connection events
tests/
├── test_transport_oshid.py, test_transport_oshid_linux.py, test_transport_oshid_windows.py
├── test_transport_fake.py, test_config.py (extended), test_transport_factory.py (extended)
├── test_engine_rpc.py, test_engine_methods.py, test_engine_poller.py, test_engine_golden.py
├── test_response_curve.py, test_vm_packetcheck.py, test_vm_geom.py, test_vm_report.py
└── golden/engine/*.jsonl         # NEW: request/reply transcripts
scripts/
├── uhid_shim.py                  # + --ms-timestamps option
├── gen_fake_device.py            # NEW: replay_table.json → fake_device.json
└── gen_eq_golden.py              # NEW: response.py → app/shared/golden/eq_curve.json
app/
├── README.md                     # NEW: layout, build/check commands, VM harness, unsigned builds note
├── Cargo.toml                    # workspace: crates/*, tauri/src-tauri, proto-slint
├── Cargo.lock
├── shared/
│   ├── layout.json               # UI geometry contract (contracts/eq-graph-ui.md)
│   └── golden/eq_curve.json
├── crates/
│   ├── engine-client/            # spawn, JSON-RPC client, events, restart-once, coalescer
│   └── eq-math/                  # curve maths + axis mapping (Rust)
├── engine/
│   ├── octapro-engine.spec       # PyInstaller one-dir spec
│   ├── build.sh                  # Linux build (run in VM)
│   ├── build-windows-wine.sh     # Windows build under wine (run in VM)
│   ├── smoke_client.py           # scripted JSON-RPC client used by scenarios
│   └── measure.py                # size/start/RSS → metrics JSON
├── tauri/                        # prototype A (shell + web UI)
│   ├── package.json, package-lock.json, tsconfig.json, vite.config.ts, index.html
│   ├── src/ main.ts engine.ts eq-graph.ts eq-math.ts layout.ts theme.css metrics.ts
│   ├── tests/ *.test.ts          # vitest
│   └── src-tauri/ Cargo.toml tauri.conf.json build.rs capabilities/default.json src/main.rs
├── proto-slint/                  # prototype B
│   ├── Cargo.toml, build.rs, ui/app.slint, src/main.rs, src/graph.rs
└── vm/                           # harness (contracts/vm-harness.md)
    ├── vm.sh sync.sh provision.sh build.sh check.sh run-scenario.sh run-all.sh measure.sh act.sh
    ├── geom.py pixel.py procstat.py packetcheck.py check_packets.py report.py
    ├── scenarios/ *.sh *.expect.json
    └── out/                      # git-ignored
```

**Structure Decision**: single repository; Python changes stay in the existing `src/octapro`
package (new `engine/` subpackage, new transports) so they are covered by the existing quality
gate and CI; all app code lives under `app/` as one Cargo workspace (shared target dir saves
build time in the VM) plus the npm project in `app/tauri/`. `.gitignore` gains `app/vm/out/`,
`app/target/`, `app/**/node_modules/`, `app/tauri/dist/`, `app/engine/build/`,
`app/engine/dist/`. Lockfiles `app/Cargo.lock` and `app/tauri/package-lock.json` are committed
(apps, reproducible builds).

## Phases (implementation order — Python first, harness early)

1. **Setup**: ignore rules, `app/` skeleton, `freeze` dependency group, `app/shared/layout.json`.
2. **VM harness core (early)**: `vm.sh`, `sync.sh`, `provision.sh`, `run-scenario.sh`, `act.sh`,
   `geom.py`, `pixel.py`, packet check + offline tests, shim `--ms-timestamps`.
3. **HID-layer transport (US2)** with offline tests → first scenario `smoke-cli` passes in the VM.
4. **Fake transport + engine (US1)** with golden transcripts.
5. **Packaged engine (US3)**: Linux build + measurement, Windows build under wine,
   `engine-linux`/`engine-wine` scenarios.
6. **Response-curve reference + golden vectors** (shared by both prototypes).
7. **Rust `engine-client` + `eq-math`**, **Tauri shell (US4)** + `shell-connect` scenario.
8. **EQ graph prototype A (web) and B (Slint) (US5)** + `eq-web`/`eq-slint` scenarios.
9. **Metrics + decision report (US7)**, full `run-all.sh`, docs, final gates.

## Follow-up features (NOT in this feature)

- F-002 Full UI screens in the chosen UI technology: channel strips, crossover panel with draggable
  HPF/LPF, EQ parameter grid, routing matrix, delay panel (car view, ms/cm/inch), source panels,
  presets M1–M6 + `.dat` import/export, bridge/link, options menu (noise gate, factory reset with
  warning, versions), language.
- F-003 Installers and packaging per OS: Tauri bundles (MSI/NSIS, DMG, AppImage/deb with the udev
  rule), unsigned-build README notes (Gatekeeper/SmartScreen workarounds), sidecar placement in
  the macOS `.app`.
- F-004 CI matrix: GitHub Actions Linux/macOS/**Windows** runners for Python gate + app checks +
  bundle builds (`tauri-action`), after the constitution amendment.
- F-005 Real-hardware confirmation of the Windows `hid.dll` path (owner).
- F-006 BLE in the app (v2); firmware-update screen (not planned for v1).
- F-007 Optional Rust port of the protocol core (golden vectors from the Python tests).

## Waits for the owner

1. **Approval gate**: nothing is pushed, no PR opened, nothing merged until the owner has seen the
   full VM run (`summary.md`, screenshots of `eq-web`, `eq-slint`, `shell-connect`) and the
   decision report, and approves.
2. **UI technology decision** from `decision-report.md` (web vs Slint).
3. **VM network**: provisioning downloads apt packages, rustup, uv, npm packages and the Windows
   CPython installer inside the VM. If the VM has no network, the owner must enable it.
4. **Proposed constitution amendment** (MINOR bump 1.0.0 → 1.1.0, not applied here; apply via a
   PR that also updates the CLAUDE.md Autoflow table):

   > **III. Quality Gate Before Push** — replace the section body with:
   > `uv run ruff check src tests`, `uv run mypy src` and `uv run pytest` MUST all be clean before
   > any push. When a change touches `app/`, the app gate MUST also be clean: `cargo fmt --check`,
   > `cargo clippy --workspace -- -D warnings` and `cargo test --workspace` in `app/`, and
   > `npm ci && npm run typecheck && npm test` in each npm project under `app/`. Tests MUST be
   > offline and need no device. Toolchain: Python 3.11, `uv`, line length 100; Rust stable;
   > Node LTS. New behaviour MUST come with a test.
   >
   > **VII. Controlled Delivery** — replace "with CI (GitHub Actions, ubuntu + macOS) green" with
   > "with CI (GitHub Actions, ubuntu + macOS + windows) green".
   >
   > **Additional Constraints** — replace the Transports bullet with:
   > Transports: USB HID control transfers (interface 4) via libusb/pyusb on Linux and macOS, via
   > the operating system's HID layer (Linux hidraw for the emulator, Windows `hid.dll`; never a
   > driver replacement) and Bluetooth LE (`bleak`, lazy import); all MUST carry the identical
   > protocol. The desktop app under `app/` MUST NOT duplicate packet layouts; it talks to the
   > Python core through the versioned engine API, and app changes MUST pass a VM end-to-end run
   > on the emulator with screenshots before merge.

   CLAUDE.md Autoflow "Repos" table, same PR: check column adds `app/vm/check.sh` (runs in the
   VM); CI column becomes "ubuntu + macOS + windows".
5. **CLAUDE.md**: the implement agent updates only the descriptive "Project Layout" and the
   transport line of the protocol cheat-sheet (constitution IV: docs change with the code, task
   T066). The **Autoflow** section (checks, CI column) changes only with the owner's amendment PR.

## Complexity Tracking

| Violation / deviation | Why needed | Simpler alternative rejected because |
|---|---|---|
| Rust/TS code without a constitution-defined gate | Owner chose Tauri + Slint prototypes | Waiting for the amendment would block the decision prototype; `app/vm/check.sh` enforces equivalent checks meanwhile |
| Engine writes without `--commit` | A live UI must write immediately | A per-write confirmation defeats the app; CLI safety is unchanged; ranges and CH0 rules still enforced |
| Two UI prototypes of the same screen | Owner wants a measured choice | Picking one without data contradicts decision 3 |
| Bash harness scripts without unit tests | `vm.sh`/`sync.sh`/`provision.sh`/`run-scenario.sh` drive QEMU and ssh | Their logic is thin; pure-logic helpers (geom, packetcheck, pixel, procstat, report) are unit-tested and the scripts are exercised by the `harness-selftest` and all other scenarios |
| `fake` transport in product code | Engine golden tests and off-VM UI work need a device stand-in inside the frozen engine | A tests-only fake cannot be used by the packaged engine |
