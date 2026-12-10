---
description: "Task list for 001-desktop-app-foundation (revised after owner corrections 2026-12-10)"
---

# Tasks: Cross-platform desktop app foundation + EQ-graph prototype

**Input**: Design documents from `specs/001-desktop-app-foundation/`
(plan.md, spec.md, research.md, data-model.md, contracts/engine-api.md, contracts/eq-graph-ui.md,
contracts/vm-harness.md, quickstart.md)

**Tests**: Required (constitution III: new behaviour comes with offline tests; owner: tests first).
Within each phase the test task comes first and must fail before the implementation task.
**All tests and scenarios run on Linux only.** macOS/Windows are only built by the build-only CI
matrix (T066–T068).

**Repo / area**: single repository `.` (this repo). Every task names its area in braces after
the story label: `{setup}`, `{harness}`, `{ui-ref}`, `{py-transport}`, `{py-engine}`,
`{py-packaging}`, `{py-curve}`, `{rust-client}`, `{tauri}`, `{web-ui}`, `{slint}`, `{ci}`,
`{report}`, `{docs}`.

**Rules that apply to every task** (not repeated below):
- Public repo (constitution I): no personal data (names, emails, home paths, hostnames, IPs, MAC
  addresses, serials), nothing from `vendor/`, no vendor images/icons/style sheets/strings dumps;
  VM paths and hosts only via the env vars of contracts/vm-harness.md. Screenshots and logs only in
  the git-ignored `app/vm/out/`; **original-app screenshots are proprietary and never committed**.
- Wording (constitution II): use only "reverse engineering", "discovery" or "analysis" (never the
  word the constitution forbids).
- Python gate after every Python task: `uv run ruff check src tests && uv run mypy src && uv run pytest`.
- App gate after every Rust/TS task: `app/vm/check.sh` (runs in the VM).
- The VM already exists with the shim, wine and the original app: **never provision or rebuild it,
  never install or change wine/the shim/the original app**. Only `app/vm/doctor.sh --install` may
  add missing build tools for our own app.
- Heavy builds one at a time (4-core host). Never run `scripts/uhid_shim.py` on the host.
- No manual test steps: every verification is a test or a harness scenario. If something truly
  needs the owner (e.g. the VM has no network), log `needs-owner` with
  `.specify/scripts/bash/progress.sh` and stop that line of work.
- Commit locally after each task (`nikakoy <nikakoy131@users.noreply.github.com>` identity);
  never push; run `app/vm/assert_untracked.sh` before every commit touching `app/vm/`.

## Format: `[ID] [P?] [Story] {area} Description`

---

## Phase 1: Setup (Shared Infrastructure)

- [x] T001 {setup} Add ignore rules to `.gitignore`: `app/vm/out/`, `app/target/`, `app/**/node_modules/`, `app/tauri/dist/`, `app/engine/build/`, `app/engine/dist/`; verify with `git check-ignore -v app/vm/out/ui-reference/x.png app/target/x` (repo `.`).
- [x] T002 {setup} Create the `app/` skeleton from plan.md "Source Code": `app/README.md` (purpose, layout, links to the spec folder, "built for Linux/macOS/Windows, tested on Linux only", "builds are unsigned", how to run `app/vm/*.sh`), `.gitkeep` in `app/shared/golden/`, `app/vm/scenarios/`, `app/vm/ref/` (repo `.`).
- [x] T003 {setup} Add a `freeze` dependency group with `pyinstaller>=6.22,<7` to `pyproject.toml` `[dependency-groups]` (not installed by plain `uv sync`); gate green (repo `.`).
- [x] T004 [P] {setup} Create the initial `app/shared/layout.json` with every number of contracts/eq-graph-ui.md (window, regions, plot rect, axis ranges, grid frequencies, point radius, hit radius, handle offsets, band selector, colours); it is revised from the UI reference in T024 (repo `.`).

---

## Phase 2: Foundational (harness core over the existing VM — blocking for every end-to-end check)

**Purpose**: thin start/sync/run wrapper and offline-tested helpers (contracts/vm-harness.md).

- [x] T005 [P] {harness} Test first: `tests/test_vm_geom.py` — loads `app/shared/layout.json` and checks `app/vm/geom.py`: 20 Hz → plot left edge, 20 kHz → right edge, 1 kHz x, +12/0/−12 dB y, inverse mapping round-trips (freq ±0.5 %, gain ±0.05 dB), channel button centres CH1/CH10, badge centre, band selector ◀/▶ centres (test adds `app/vm` to `sys.path`) (repo `.`).
- [x] T006 [P] {harness} Implement `app/vm/geom.py` (stdlib only; CLI `geom.py point --freq F --gain G`, `channel N`, `badge`, `field freq|gain|q|band`, `band-prev`, `band-next` printing `x y`) to pass T005 (repo `.`).
- [x] T007 [P] {harness} Test first: `tests/test_vm_packetcheck.py` — synthetic shim logs (lines `    req: e0 a2 …` built with `octapro.protocol.packet` builders, `### label` markers, second and ms timestamps) fed to `app/vm/packetcheck.py`: (a) MATCH / MISMATCH / NO-BUILDER counts via `scripts/diff_app_capture.py`'s classification, (b) expectation JSON (`last_eq_band` ch/band/gain±tol/freq±%/q±tol, `present` packet hex, `absent_addr` e.g. CH0 DSP writes, `addr_for_ch`), (c) result shaped as data-model.md `ScenarioRun.packet_check` (repo `.`).
- [x] T008 [P] {harness} Implement `app/vm/packetcheck.py` (pure logic; imports `scripts/diff_app_capture.py` by path) and `app/vm/check_packets.py` (CLI `check_packets.py <run_dir> <expect.json>` → `packets.txt`, merges data-model.md `ScenarioRun.packet_check` into `summary.json`, exit 1 on failure) to pass T007 (repo `.`).
- [x] T009 {harness} Add `--ms-timestamps` to `scripts/uhid_shim.py` (log time `HH:MM:SS.mmm`; default output unchanged) and make `scripts/diff_app_capture.py` and `app/vm/packetcheck.py` accept both formats; extend T007 with a ms-timestamp log (repo `.`).
- [x] T010 [P] {harness} Implement `app/vm/pixel.py` (RGB at x,y from a PNG with stdlib `zlib`/`struct`; `is_close(rgb, hex, tol)`) with `tests/test_vm_pixel.py` using a generated PNG (repo `.`).
- [x] T011 [P] {harness} Implement `app/vm/procstat.py` (CPU % and RSS of a process tree by root PID or name pattern from `/proc` at 10 Hz for N s → JSON) with `tests/test_vm_procstat.py` on a fake `/proc` tree in `tmp_path` (repo `.`).
- [x] T012 {harness} Implement `app/vm/vm.sh start|stop|status` and `app/vm/sync.sh` per contracts/vm-harness.md: `status` = ssh reachable; `start` no-op if reachable, else boot the **existing** image with own pidfile; `stop` only its own PID; never modify the image, never touch other QEMU processes; `sync.sh` rsyncs to `~/octapro` with the contract's excludes. Run `vm.sh start && vm.sh status && sync.sh` (repo `.`).
- [x] T013 {harness} Implement `app/vm/doctor.sh [--install]` per research.md C12 (report presence of python3+venv/pip, Xvfb, xdotool, `import`, xterm, wine, `$OCTAPRO_VM_LAB/scapy/all.py`, original app, Rust, Node, WebKitGTK 4.1 dev, Slint libs, guest venv `~/octapro/.venv-vm`; `--install` adds only what our app misses: apt list of C12, user-local rustup stable + clippy/rustfmt, guest venv with `pip install -e . pyinstaller`; download failure → exit 3 "needs owner: VM has no network"; never touches wine, the shim or the original app). Run `doctor.sh` then `doctor.sh --install`; on exit 3 log `needs-owner` and continue with offline tasks (repo `.`).
- [x] T014 {harness} Implement `app/vm/act.sh`, `app/vm/assert_untracked.sh` and `app/vm/run-scenario.sh <name> [--keep]` per contracts/vm-harness.md (Xvfb `:99` 1600×1000×24; shim = `sudo PYTHONPATH=$OCTAPRO_VM_LAB python3 ~/octapro/scripts/uhid_shim.py … --log <run>/shim.log --ms-timestamps`, stale log deleted first; wait ≤ 10 s for the new `/dev/hidraw*`, `chmod 666`; copy results back; `check_packets.py` when an expect file exists; `summary.json` per data-model.md `ScenarioRun.run_id`, `ScenarioRun.scenario`, `ScenarioRun.target`, `ScenarioRun.steps`, `ScenarioRun.result`); add `app/vm/scenarios/harness-selftest.sh` (xterm with `uname -a`, one screenshot) and run it (repo `.`).

**Checkpoint**: `run-scenario.sh harness-selftest` passes and leaves a screenshot in `app/vm/out/`.

---

## Phase 3: User Story 2 — Linux HID-layer access method for the emulator (Priority: P1)

**Goal**: `--transport hid` reaches the amp through Linux hidraw.

**Independent Test**: offline unit tests with fake backends; `smoke-cli` scenario in the VM (Phase 4).

- [x] T015 [P] [US2] {py-transport} Test first: `tests/test_transport_oshid.py` — `HidLayerTransport` with an injected fake `HidBackend`: open sends session-open (bytes == `build_session_open()`), `transact` writes `00`+256 bytes and returns the 256 bytes after the report-ID byte, wrong payload length asserts, backend timeout → `TransportTimeout`, no device → `DeviceNotFound`, `device_index` out of range, keepalive interval = USB value, lock held during transact, `default_backend()` on a non-Linux platform raises an error that says to use `--transport usb` (repo `.`).
- [x] T016 [P] [US2] {py-transport} Test first: `tests/test_transport_oshid_linux.py` — fake sysfs tree in `tmp_path` with three hidraw nodes (media-key interface with consumer usage page, the vendor `06 00 ff` interface, another VID) → only the vendor one is picked (`uevent` `HID_ID=0003:00008888:00001234`); `HIDIOCGINPUT(257)` ioctl number correct; write/ioctl go through injectable callables; `EIO`/`ETIMEDOUT` → `TransportTimeout` (repo `.`).
- [x] T017 [US2] {py-transport} Implement `src/octapro/transport/oshid.py` (`HidBackend` Protocol `enumerate/open/write_output/get_input/close`, `HidLayerTransport(KeepaliveMixin)`, `default_backend()` — Linux only; shaped so the Windows backend of follow-up F-005 can be added later without changes) — pass T015 (repo `.`).
- [x] T018 [US2] {py-transport} Implement `src/octapro/transport/oshid_linux.py` per research.md C3 — pass T016 (repo `.`).
- [x] T019 [US2] {py-transport} Test first then implement config + factory + CLI: extend `tests/test_config.py` and `tests/test_transport_factory.py` (kind `hid` accepted and persisted; `fake` accepted only as override and never saved; factory returns `HidLayerTransport` for `hid`); change `src/octapro/config.py` (data-model.md `TransportKind`), `src/octapro/transport/__init__.py` (hid; fake hook in T033), `src/octapro/cli.py` (`--transport usb|ble|hid`, `config set-transport hid`), `src/octapro/commands/config_cmd.py` (repo `.`).
- [x] T020 [US2] {docs} Update `README.md` "Transports" (new `hid` method: Linux hidraw, used with the emulator; USB stays default; Windows HID backend is a follow-up) and module docstrings (repo `.`).

---

## Phase 4: User Story 6 — Automated VM verification with screenshots (Priority: P2, built early)

**Goal**: real end-to-end scenarios over the existing VM.

**Independent Test**: `smoke-cli` passes with screenshots and a MATCH-only packet check.

- [x] T021 [US6] {harness} Write `app/vm/scenarios/smoke-cli.sh` + `smoke-cli.expect.json`: in an xterm on `:99`, using the guest venv, run `octaproctl --transport hid info`, `read channel 1`, an EQ write for ch1 band 12 gain +3 and a mute write for ch3 with `--commit` (real option names from `src/octapro/cli.py`); screenshot after each; expectations: last EQ packet ch1 band 12 gain 3.0 ±0.05, mute packet ch3 present, no CH0 `0x0a` packet (repo `.`).
- [x] T022 [US6] {harness} Run `sync.sh && run-scenario.sh smoke-cli`; fix hidraw issues in `src/octapro/transport/oshid_linux.py` with regression tests in `tests/test_transport_oshid_linux.py`; log the result with `progress.sh` (repo `.`).
- [x] T023 [US6] {harness} Implement `app/vm/run-all.sh` (our-app scenarios `harness-selftest smoke-cli engine-linux shell-connect eq-web eq-slint` in order; missing artefacts → `skipped`; writes `summary.md`) and `app/vm/build.sh`/`app/vm/check.sh` stubs with the target lists of contracts/vm-harness.md; `build.sh` records each target's build and dependency-install time to `metrics/build-times.json` as data-model.md `Measurement` records (`Measurement.metric` = `build_seconds`) (repo `.`).

**Checkpoint**: `smoke-cli` PASS with screenshots → US2 + US6 proven together.

---

## Phase 5: User Story 8 — Screenshot reference of the original app (Priority: P2)

**Goal**: local-only screenshots of every screen/tab/dialog of the original vendor app (under wine
in the existing VM against the shim) plus a words-only analysis that drives the UI contract.

**Independent Test**: `ref-original` produces one screenshot per walk step in
`app/vm/out/ui-reference/<run_id>/`; `assert_untracked.sh` passes; `ui-reference.md` has a
section per screen.

- [x] T024 [P] [US8] {ui-ref} Test first: `tests/test_vm_walk.py` — `app/vm/walk.py` loads `app/vm/ref/walk.json` (steps: `name`, `actions` list of xdotool argument lists, optional `cancel` actions, `state_changing` flag) and validates it: unique names, every `state_changing` step has `cancel` actions and no "confirm" action, output file names `NN-<name>.png`; renders the shell commands passed to `act.sh` (repo `.`).
- [x] T025 [US8] {ui-ref} Implement `app/vm/walk.py` and `app/vm/scenarios/ref-original.sh` per research.md C16 and contracts/vm-harness.md (`WINEPREFIX=$OCTAPRO_VM_WINEPREFIX WINEARCH=win32 WINEDEBUG=-all wine "$OCTAPRO_VM_VENDOR_APP"`, wait for the window, click the badge once to connect, then the walk; results to `app/vm/out/ui-reference/<run_id>/`; run `assert_untracked.sh` at the end) — pass T024 (repo `.`).
- [x] T026 [US8] {ui-ref} Build `app/vm/ref/walk.json` iteratively: run `ref-original` with only the connect step, look at the screenshot, add coordinates for the next screens, re-run, until the walk covers every item of the `ref-original` row in contracts/vm-harness.md (all CH1–CH10 tabs, EQ graph with selected point, EQ PASS on/off, crossover drop-downs, speaker-type drop-down, main volume, delay panel ms/cm/inch, routing matrix, link row, source drop-downs, options menu and each dialog, Bridge, Save, Load — state-changing ones cancelled). Coordinates are plain numbers; nothing from the vendor files is copied (repo `.`).
- [x] T027 [US8] {ui-ref} Write `specs/001-desktop-app-foundation/ui-reference.md`: per walked screen, a words-only description (regions and their order, approximate proportions of the 1600×1000 capture, controls and their kinds, interaction hints seen, colours in plain words with our own hex approximations); a dedicated EQ-graph section (axis ranges and labels, grid density, point look, Q handles, readout/grid under the graph, EQ PASS overlay) and a list of differences from contracts/eq-graph-ui.md; no images, no copied strings dumps (repo `.`).
- [x] T028 [US8] {ui-ref} Update `app/shared/layout.json` and contracts/eq-graph-ui.md from `ui-reference.md` (scaled to 1280×800; keep the interaction rules unless the reference shows otherwise), add the "Changes from the UI reference" list to the contract, and rerun `tests/test_vm_geom.py` (repo `.`).

**Checkpoint**: UI reference captured locally; layout contract final before any prototype work.

---

## Phase 6: User Story 1 — Engine controlled over the JSON-RPC message interface (Priority: P1) 🎯 MVP

**Goal**: `python -m octapro.engine` implements contracts/engine-api.md (api_version 1).

**Independent Test**: golden transcripts against the `fake` transport, offline.

- [x] T029 [P] [US1] {py-transport} Write `scripts/gen_fake_device.py` (reads `docs/replay_table.json`, extracts the session-open ack, a keepalive response and READ_BLOCK responses for CH0..CH10, writes `src/octapro/transport/fake_device.json` as hex strings), generate the fixture, and make sure it is package data (wheel + PyInstaller) (repo `.`).
- [x] T030 [P] [US1] {py-transport} Test first: `tests/test_transport_fake.py` — `FakeTransport` answers session-open, keepalive (parse via `parse_keepalive_knob_vol`/`parse_keepalive_source`), READ_BLOCK ch1..10 (parse with `parse_channel_block`); after `build_eq_band(1, 12, 3.0, 400, 2.0)` a re-read shows band 12 = 400 Hz/+3.0/Q 2.0; same for gain, mute, phase, HPF, LPF, master volume; unknown packets get a generic ack and are recorded in `.sent` (repo `.`).
- [x] T031 [US1] {py-transport} Implement `src/octapro/transport/fake.py` (`FakeTransport(KeepaliveMixin)`, fixture via `importlib.resources`, patches block bytes at the offsets of `protocol/channel.py`/`eq.py`, records sent packets) — pass T030 (repo `.`).
- [x] T032 [P] [US1] {py-engine} Test first: `tests/test_engine_rpc.py` — framing per contracts/engine-api.md "Framing rules": parse error (`id: null`, -32700), invalid request (-32600), unknown method (-32601), bad params (-32602 with `data.field`), > 64 KiB line, one reply per id, events have no id, compact JSON lines, nothing but messages on stdout, EOF → clean exit; in-memory streams (repo `.`).
- [x] T033 [US1] {py-engine} Implement `src/octapro/engine/__init__.py`, `rpc.py` (validation per data-model.md `Request.id` and `Request.params`, reply/event shapes per `Reply` and `Event`; error mapping `DeviceNotFound`→-32002, `TransportTimeout`→-32003, builder `ValueError`→-32004, forbidden→-32005, other transport/OS errors→-32006, unsupported transport (incl. `hid` off Linux, `ble`)→-32007, busy→-32008, not connected→-32001; stdout writer lock) and `__main__.py` (`main()`, `--log-level`, `--research-log`, logging to stderr only); add `octapro-engine = "octapro.engine.__main__:main"` to `[project.scripts]`; register `fake` as an override-only kind in `src/octapro/transport/__init__.py` — pass T032 (repo `.`).
- [x] T034 [P] [US1] {py-engine} Test first: `tests/test_engine_methods.py` — every method of the contract table against `FakeTransport`: `engine.hello` (api_version 1, complete methods list), `device.connect` (state machine of data-model.md "Engine state machine", `event.connection` sequence, `device_count`, `ble` → -32007, second connect to another target → -32008), `channel.read` (`ChannelState`), `master.read` (`MasterState`), each write method's `WriteResult` (`packet_hex` == builder output; `applied` quantised), `dry_run` while disconnected, out-of-range → -32004 with no packet sent, `ch` 0 or 11 → -32602 with no packet sent (repo `.`).
- [x] T035 [US1] {py-engine} Implement `src/octapro/engine/serialize.py` (JSON per data-model.md `ChannelState.ch`, `ChannelState.gain_db`, `ChannelState.delay_ms`, `ChannelState.muted`, `ChannelState.phase_inverted`, `ChannelState.speaker_type`, `ChannelState.hpf`, `ChannelState.lpf`, `ChannelState.eq`, `ChannelState.eq_bypass` (null), `ChannelState.raw_hex` (only with `include_raw`); `MasterState.volume_db`, `MasterState.preset_slot`, `MasterState.noise_gate_db`, `MasterState.firmware`; `WriteResult.sent`, `WriteResult.applied`, `WriteResult.packet_hex`; `Crossover.slope_db_oct` and `Crossover.type` names; unknown slope/type bytes → `"unknown:<hex>"` + `warn_unknown`) and `src/octapro/engine/methods.py` (method table calling only the builders/parsers listed in contracts/engine-api.md; `EqBand.band`, `EqBand.freq_hz`, `EqBand.gain_db`, `EqBand.q`, `Crossover.freq_hz` ranges are enforced by the builders; the engine checks types and `ch` 1..10; `device_count` per data-model.md "Engine state machine" notes) — pass T034 (repo `.`).
- [X] T036 [P] [US1] {py-engine} Test first: `tests/test_engine_poller.py` — `FakeTransport` + fake clock: keepalive every `keepalive_interval_s` under the transport lock; `event.knob` emitted once on subscribe and only on change; three consecutive timeouts → `event.connection {state:"disconnected", reason:"timeout"}` and transport closed; requests never interleave with a keepalive (repo `.`).
- [X] T037 [US1] {py-engine} Implement `src/octapro/engine/poller.py` (events per data-model.md `KnobEvent.volume_db`, `KnobEvent.knob_step`, `KnobEvent.knob_exact`, `KnobEvent.source`, `KnobEvent.source_name`) and wire `events.subscribe`/connect/disconnect to it (no `start_keepalive()` in the engine) — pass T036 (repo `.`).
- [X] T038 [US1] {py-engine} Test first then implement golden transcripts `tests/golden/engine/hello_connect_read.jsonl`, `eq_writes.jsonl` (incl. the live-captured band 18 +6 dB packet), `errors.jsonl`, `events.jsonl` in the `> `/`< ` format of contracts/engine-api.md, replayed by `tests/test_engine_golden.py` against a subprocess `python -m octapro.engine` (fake transport) line by line (repo `.`).

**Checkpoint**: Python gate green; quickstart.md §1 engine command works with `fake`.

---

## Phase 7: User Story 3 — Engine packaged as one small self-contained program (Priority: P1)

**Goal**: frozen Linux engine, tested and measured in the VM (macOS/Windows builds come from T066–T068).

**Independent Test**: frozen engine answers `engine.hello` with no Python on PATH; metrics JSON written.

- [X] T039 [P] [US3] {py-packaging} Test first: `tests/test_engine_smoke_client.py` — `app/engine/smoke_client.py` (stdlib only; `--engine CMD…`, `--transport`, `--script default|metrics`, `--json-out`) against `python -m octapro.engine` with `fake`: hello/connect/channel.read/eq.set_band/channel.set_mute/shutdown, one line per step, exit 0 (repo `.`).
- [X] T040 [US3] {py-packaging} Implement `app/engine/smoke_client.py` to pass T039 (repo `.`).
- [X] T041 [US3] {py-packaging} Write `app/engine/octapro-engine.spec` (PyInstaller one-dir, entry `octapro.engine.__main__:main`, data `octapro/transport/fake_device.json`, excludes `bleak typer scapy capstone pefile pytest`, `strip` on Linux/macOS only, `upx=False`, executable name `octapro-engine` on every OS) and `app/engine/build.sh` (`--distpath app/engine/dist --workpath app/engine/build`; `ONEFILE=1` variant into `dist-onefile/`); add `engine` to `app/vm/build.sh`; build in the VM; run `smoke_client.py --engine app/engine/dist/octapro-engine/octapro-engine --transport fake` normally and under `env -i PATH=/usr/bin:/bin` with no python on that PATH, and check `ldd` resolves `libpython*` inside the dist dir (US3 AS1) (repo `.`).
- [X] T042 [P] [US3] {py-packaging} Test first then implement `app/engine/measure.py` + `tests/test_engine_measure.py`: `size_disk_bytes`, `size_tgz_bytes`, `first_reply_ms` (median of 5 hello runs), `rss_kb` (VmRSS after hello) → data-model.md `Measurement` records (`Measurement.target`, `Measurement.metric`, `Measurement.value`, `Measurement.unit`, `Measurement.environment`, `Measurement.date`) in `metrics/engine-linux.json` (repo `.`).
- [X] T043 [US3] {harness} Write `app/vm/scenarios/engine-linux.sh`/`.expect.json` (xterm shows `smoke_client.py --transport hid` against the frozen engine; expectations: hello ok, channel 1 read, EQ ch1 band 12 MATCH, mute ch3 present, no CH0 DSP packet) and run it (repo `.`).
- [X] T044 [US3] {py-packaging} Implement the `engine` target of `app/vm/measure.sh` (one-dir and one-file) and run it; check SC-002 (< 1000 ms, < 40 MB) and log the numbers with `progress.sh` (repo `.`).

---

## Phase 8: User Story 4 — App shell starts, connects and shows the original look (Priority: P2)

**Goal**: Tauri 2 shell + shared Rust engine-client.

**Independent Test**: `shell-connect` scenario in the VM.

- [X] T045 [US4] {rust-client} Create the Cargo workspace `app/Cargo.toml` (members `crates/engine-client`, `crates/eq-math`, `tauri/src-tauri`, `proto-slint`; `[workspace.dependencies]` serde/serde_json/thiserror; `[profile.release] lto = true, codegen-units = 1, strip = true, opt-level = "s"`), empty member crates, `app/rust-toolchain.toml` (stable + clippy + rustfmt); fill `app/vm/check.sh` with `cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace` (repo `.`).
- [X] T046 [P] [US4] {rust-client} Test first: `app/crates/engine-client/tests/client.rs` — scripted fake engine: hello + api_version check (mismatch → `Error::ApiMismatch`), id pairing with interleaved events, per-request timeouts, non-JSON stdout line ignored and logged, engine exit → `Event::EngineExited`, restart-once (second exit → no restart), shutdown sends `engine.shutdown` then kills after 2 s (repo `.`).
- [X] T047 [P] [US4] {rust-client} Test first: `app/crates/engine-client/tests/coalesce.rs` — `eq.set_band` coalescing: latest wins per `(ch, band)`, ≤ 1 send per 33 ms per key (fake clock), final value flushed on `flush(ch, band)`, keys independent (repo `.`).
- [X] T048 [US4] {rust-client} Implement `app/crates/engine-client/src/{lib.rs,rpc.rs,process.rs,coalesce.rs,types.rs}` (serde types for every method/event of contracts/engine-api.md and data-model.md shapes; engine path from `OCTAPRO_ENGINE` or `<exe_dir>/engine/octapro-engine` with `.exe` on Windows — path logic only, no Windows-specific behaviour) — pass T046/T047 (repo `.`).
- [X] T049 [US4] {tauri} Scaffold `app/tauri/` (Vite + TypeScript, no UI framework; scripts `dev`, `build`, `typecheck`, `test` (vitest); `src-tauri/tauri.conf.json`: window 1280×800 non-resizable, title "OctaPro (prototype A)", CSP without remote origins, `bundle.targets: "all"`, `bundle.resources` mapping `../../engine/dist/octapro-engine/` → `engine/`, identifier, icons generated by us with `tauri icon` from our own simple SVG; `capabilities/default.json` with only the app's commands/events); commit `package-lock.json`; extend `app/vm/check.sh` with `npm ci && npm run typecheck && npm test` (repo `.`).
- [X] T050 [US4] {tauri} Implement `app/tauri/src-tauri/src/main.rs`: spawn engine via `engine-client`, `engine.hello`, `device.connect` with `OCTAPRO_TRANSPORT` (default `usb`), `events.subscribe`, forward events as Tauri events, commands `engine_call`, `eq_set_band_coalesced`, `eq_flush`; window close → `engine.shutdown`; restart-once surfaced as events (repo `.`).
- [X] T051 [P] [US4] {web-ui} Test first: `app/tauri/tests/layout.test.ts` — `layout.ts` reads `app/shared/layout.json` and returns the contract rectangles; `badge.ts` state → text/colour (`Connected` green / `Disconnect` red) (repo `.`).
- [X] T052 [US4] {web-ui} Implement `app/tauri/src/{main.ts,engine.ts,layout.ts,badge.ts,theme.css}` and `index.html`: top bar, badge, channel selector placeholder, status line, theme from contracts/eq-graph-ui.md "Look" (our own colours, informed by `ui-reference.md`; no vendor assets) — pass T051 (repo `.`).
- [X] T053 [US4] {harness} Add `tauri` to `app/vm/build.sh` (`npm ci && npm run tauri build -- --bundles deb` + raw release binary) and write `app/vm/scenarios/shell-connect.sh`/`.expect.json` (`OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE=<frozen engine> WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`; badge green within 3 s; kill shim → red; restart shim → green; `pkill -f octapro-engine` → restarted once, green; `xdotool windowclose` → no engine process within 3 s); build in the VM and run (repo `.`).

---

## Phase 9: User Story 5 — Interactive EQ graph in both UI technologies (Priority: P2)

**Goal**: prototype A (web canvas in Tauri) and prototype B (Slint) implementing
contracts/eq-graph-ui.md (as updated by T028) identically.

**Independent Test**: `eq-web` and `eq-slint` scenarios in the VM.

- [X] T054 [P] [US5] {py-curve} Test first: `tests/test_response_curve.py` — `octapro.protocol.response`: flat EQ → 0 dB; peaking +6 dB @1 kHz Q 1 → +6.0 dB at 1 kHz (±0.01), log-symmetric; RBJ formula at fs 48 kHz; HPF/LPF at fc: Butterworth −3.01 dB, Linkwitz-Riley (even) −6.02 dB, Bessel −3.01 dB; asymptotic slopes `(code+1)*6` dB/oct; odd-order LR drawn as Butterworth (research.md C7) (repo `.`).
- [X] T055 [US5] {py-curve} Implement `src/octapro/protocol/response.py` (`channel_response_db(bands, hpf, lpf, freqs, fs=48000)`) — pass T054; write `scripts/gen_eq_golden.py` producing `app/shared/golden/eq_curve.json` (≥ 6 configurations, all three filter types, slopes 12/24/48, 200 log-spaced freqs) and commit it (repo `.`).
- [X] T056 [P] [US5] {rust-client} Test first then implement `app/crates/eq-math` (`tests/golden.rs` vs `app/shared/golden/eq_curve.json` within 0.01 dB; `tests/axis.rs` freq↔x, gain↔y vs `app/shared/layout.json`) in `app/crates/eq-math/src/lib.rs` (repo `.`).
- [X] T057 [P] [US5] {web-ui} Test first: `app/tauri/tests/eq-math.test.ts` (golden within 0.01 dB) and `app/tauri/tests/eq-graph.test.ts` (hit radius 10, highest band wins ties; drag → gain snapped 0.1 dB and clamped per data-model.md `EqBand.gain_db`; horizontal drag → freq rounded 1 Hz and clamped per `EqBand.freq_hz`; wheel → Q ×/÷ 1.1 snapped and clamped per `EqBand.q`; arrow-key steps; typed out-of-range values clamped; click without move → no write; ◀/▶ band selection wraps 31→1 per `EqBand.band`) (repo `.`).
- [X] T058 [US5] {web-ui} Implement `app/tauri/src/eq-math.ts`, `app/tauri/src/eq-graph.ts` (canvas with DPR scaling; grid/labels/curve/points/Q handles/EQ PASS overlay per the contract; curve includes HPF/LPF read-only (FR-016); edits only the selected channel, no link/bridge (FR-016a)), readout with band selector, CH1–CH10 selector calling `channel.read`, writes via `eq_set_band_coalesced` + `eq_flush` on mouse up, adopt data-model.md `WriteResult.applied`, reconnect → re-read without replay — pass T057 (repo `.`).
- [X] T059 [US5] {web-ui} Implement `app/tauri/src/metrics.ts` + Rust side: with `OCTAPRO_METRICS_FILE`, append `ready`, per-second `frames` while dragging and `release` (wall ms) lines (research.md C11); vitest for the frame counter (repo `.`).
- [X] T060 [US5] {slint} Implement prototype B in `app/proto-slint/` (`slint` with `renderer-software`, `backend-winit`; `build.rs`; `ui/app.slint` with top bar, badge, CH selector, graph, readout with band selector, status line; `src/graph.rs` Path commands from `eq-math` incl. HPF/LPF read-only (FR-016), point positions; `src/main.rs` uses `engine-client` like the Tauri shell incl. coalescing, restart-once, metrics hooks; edits only the selected channel (FR-016a); window 1280×800 fixed; `SLINT_BACKEND=winit-software` default) with `#[cfg(test)]` tests in `src/graph.rs` mirroring T057's value rules (repo `.`).
- [X] T061 [US5] {harness} Add `slint` to `app/vm/build.sh` and write `app/vm/scenarios/eq-common.sh` (contract steps using `geom.py` coordinates; screenshot after each), `eq-web.sh`, `eq-slint.sh` and `eq.expect.json` (tolerances of the contract; CH5 packets addr `0x05b7`; no CH0 packet; all writes MATCH) (repo `.`).
- [ ] T062 [US5] {harness} Build `tauri` and `slint` in the VM one at a time (`cargo clean -p` between if free disk < 3 GiB) and run `eq-web` and `eq-slint`; fix defects with regression tests; both PASS with screenshots (repo `.`).

---

## Phase 10: User Story 7 — Decision report for the owner (Priority: P3)

- [ ] T063 [P] [US7] {harness} Write `app/vm/scenarios/metrics-web.sh`, `metrics-slint.sh` and the `proto-web`/`proto-slint` targets of `app/vm/measure.sh`: 5 launches (start_to_ready to the `ready` line), idle 10 s (procstat CPU/RSS of shell + WebKit helpers + engine), 10 s scripted drag on band 12 (fps from `frames`), `release_to_packet_ms` (shim ms timestamp − `release` wall ms), Linux bundle sizes (`.deb`, raw binary, engine dir, tgz) → data-model.md `Measurement` records with `Measurement.environment` and `Measurement.target_value` in `metrics/proto-web.json` / `metrics/proto-slint.json` (repo `.`).
- [X] T064 [P] [US7] {report} Test first then implement `app/vm/report.py` + `tests/test_vm_report.py`: renders side-by-side metric tables (bundle size, engine size, start_to_ready, rss idle/drag, cpu idle/drag, fps, release→packet, build_seconds; target from SC-002..005 and pass/fail; source file per number) between `<!-- metrics:begin -->`/`<!-- metrics:end -->` in `decision-report.md`, leaving the narrative untouched (repo `.`).
- [ ] T065 [US7] {report} Run `measure.sh proto-web` and `measure.sh proto-slint` (one at a time), then write `specs/001-desktop-app-foundation/decision-report.md`: metric tables via `report.py`; screenshot list (relative paths under `app/vm/out/<run_id>/`, not committed); faithfulness of each prototype against `ui-reference.md` (in words); build effort on Linux (measured) and the macOS/Windows build-only results once the CI matrix has run (otherwise "pending first approved push"); licence notes (Slint royalty-free/GPLv3 vs MIT repo; Tauri MIT/Apache); risks; recommendation; the question to the owner (web or Slint) (repo `.`).

---

## Phase 11: User Story 3 (continued) — Build-only matrix for Linux, macOS, Windows (FR-027)

**Goal**: the shell, both prototypes and the engine compile and bundle on all three OSes with the
frameworks' standard steps; no tests there (research.md C17).

**Independent Test**: `tests/test_app_build_workflow.py` and `actionlint` pass locally; the real
run happens on the first approved push.

- [X] T066 [P] [US3] {ci} Test first: `tests/test_app_build_workflow.py` — reads `.github/workflows/app-build.yml` as text (PyYAML is not a project dependency; do not add one — use plain string/regex checks, no skips) and asserts: matrix OS list exactly `ubuntu-22.04`, `macos-latest`, `windows-latest`; jobs build the engine (PyInstaller with `app/engine/octapro-engine.spec`), prototype A (tauri build) and prototype B (`cargo build --release -p proto-slint`); no step runs `pytest`, `cargo test`, `npm test`, `vitest`, scenarios or signing; artefacts uploaded per OS (repo `.`).
- [X] T067 [US3] {ci} Write `.github/workflows/app-build.yml` per research.md C17 (triggers on changes to `app/**`, `src/**`, `pyproject.toml`, the workflow itself; Linux apt deps for WebKitGTK/Slint only on ubuntu; `permissions: contents: read`; no secrets) — pass T066; existing `.github/workflows/ci.yml` unchanged (repo `.`).
- [X] T068 [US3] {ci} Static check: download a pinned `actionlint` release binary into the scratch area (not the repo) and run it on `.github/workflows/app-build.yml`; fix findings; note in `app/README.md` "CI" that macOS/Windows jobs build only, are untested, and that the Windows engine cannot reach an amp until follow-up F-005 (repo `.`).

---

## Phase 12: Polish & Cross-Cutting Concerns

- [ ] T069 {harness} Full sequence: `vm.sh start`, `sync.sh`, `doctor.sh`, `build.sh all`, `check.sh`, `run-all.sh`; all our-app scenarios PASS; `summary.md` lists screenshots; `assert_untracked.sh` passes (repo `.`).
- [X] T070 [P] {docs} Finish `app/README.md` (layout, prerequisites, harness commands, outputs, env vars, VM gotchas of research.md C12, "built for all three OSes, tested on Linux only", unsigned-build note, follow-ups of plan.md) and add a "Desktop app (prototype)" pointer section to `README.md` (repo `.`).
- [X] T071 {docs} Constitution IV docs sync: update CLAUDE.md "Project Layout" (`src/octapro/engine/`, `transport/oshid.py`, `oshid_linux.py`, `fake.py`, `protocol/response.py`, the `app/` tree, the new workflow, new tests and scripts) and the transport line of its protocol cheat-sheet (`--transport hid`, Linux hidraw), and PROTOCOL.md "Transport" (Linux HID-layer path for the emulator; Windows `hid.dll` path described as a not-yet-built follow-up). Do **not** touch the CLAUDE.md Autoflow section or `.specify/memory/constitution.md` (plan.md "Waits for the owner") (repo `.`).
- [ ] T072 [P] {docs} Public-repo review of the branch diff (`git diff chore/speckit-setup...HEAD` + untracked files): no personal data, nothing from `vendor/`, no screenshots (ours or the original app's) or logs committed, no VM host/IP/key, wording rule; `ui-reference.md` words only; record the check in `decision-report.md` "Publication check" (repo `.`).
- [ ] T073 {docs} Final gates: Python gate on the host, `app/vm/check.sh`, `quickstart.md` steps 1–2b; log `done` with `progress.sh` and stop — **no push, no PR**: the owner reviews screenshots, the UI reference and the decision report first (repo `.`).

---

## Dependencies & Execution Order

- Phase 1 → Phase 2 (harness core) → **US2** (P3) → **US6** smoke (P4) → **US8** UI reference (P5)
  → **US1** (P6) → **US3** engine (P7) → **US4** (P8) → **US5** (P9) → **US7** (P10) →
  **US3 build matrix** (P11) → Polish.
- US8 only needs Phase 2 (it runs the original app, not our code) and must finish before any UI
  work (T049+) because T028 finalises the layout contract.
- US1 is tested offline with `fake` and does not need US2/US8 code; it is ordered after them so
  the VM path and the layout are settled early.
- US3 needs US1. US4 needs US3 (frozen engine) and T045–T048. US5 needs US4 and T054–T056. US7
  needs US5. Phase 11 needs the engine spec (T041), the Tauri project (T049) and the Slint crate
  (T060). T014 is needed by every scenario task.
- Python-side work (T015–T044, T054–T055) lands before any UI prototype task (T049+).

### Parallel opportunities

- Phase 2: T005/T006, T007/T008, T010, T011.
- US2: T015, T016 tests in parallel; then T017 → T018.
- US1: T029, T030, T032, T034, T036 tests/fixtures in parallel; implementations follow their tests.
- US3: T039 and T042 in parallel. US4: T046, T047, T051 after T045. US5: T054, T056, T057
  (T056/T057 need T055's golden file). Phase 11: T066 anytime after T060.
- Heavy builds (T041, T053, T062) and all VM scenarios are **never** parallel (4-core host).

### Parallel example (US1)

```text
T030 tests/test_transport_fake.py  |  T032 tests/test_engine_rpc.py  |  T034 tests/test_engine_methods.py
```

## Implementation Strategy

1. **MVP** = Phases 1–6: hidraw transport proven in the VM with screenshots, original-app UI
   reference captured locally, engine tested offline.
2. Add US3 (Linux packaged engine) → measured engine.
3. Add US4 (shell) → `shell-connect` screenshots.
4. Add US5 (both EQ graphs) → `eq-web`/`eq-slint` screenshots.
5. Add US7 → decision report; Phase 11 → build-only matrix; polish; hand over to the owner.
   Never push.
