---
description: "Task list for 001-desktop-app-foundation"
---

# Tasks: Cross-platform desktop app foundation + EQ-graph prototype

**Input**: Design documents from `specs/001-desktop-app-foundation/`
(plan.md, spec.md, research.md, data-model.md, contracts/engine-api.md, contracts/eq-graph-ui.md,
contracts/vm-harness.md, quickstart.md)

**Tests**: Required (constitution III: new behaviour comes with offline tests; owner: tests first).
Within each phase the test task comes first and must fail before the implementation task.

**Repo / area**: single repository `.` (this repo). Every task names its area in brackets after
the story label: `{setup}`, `{harness}`, `{py-transport}`, `{py-engine}`, `{py-packaging}`,
`{py-curve}`, `{rust-client}`, `{tauri}`, `{web-ui}`, `{slint}`, `{report}`, `{docs}`.

**Rules that apply to every task** (not repeated below):
- Public repo (constitution I): no personal data (names, emails, home paths, hostnames, IPs, MAC
  addresses, serials), nothing from `vendor/`, no vendor images/icons/style sheets/strings; VM
  paths and hosts only via the env vars of contracts/vm-harness.md. Screenshots and logs only in
  the git-ignored `app/vm/out/`.
- Wording (constitution II): use only "reverse engineering", "discovery" or "analysis" (never the word the constitution forbids).
- Python gate after every Python task: `uv run ruff check src tests && uv run mypy src && uv run pytest`.
- App gate after every Rust/TS task: `app/vm/check.sh` (runs in the VM).
- Heavy builds one at a time (4-core host; VM 2 vCPU).
- Never run `scripts/uhid_shim.py` on the host; only inside the VM via the harness.
- No manual test steps: every verification is a test or a harness scenario. If something truly
  needs the owner (e.g. the VM has no network), log `needs-owner` with
  `.specify/scripts/bash/progress.sh` and stop that line of work.
- Commit locally after each task (`nikakoy <nikakoy131@users.noreply.github.com>` identity);
  never push.

## Format: `[ID] [P?] [Story] {area} Description`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: repo skeleton and ignore rules for the app tree.

- [ ] T001 {setup} Add ignore rules to `.gitignore`: `app/vm/out/`, `app/target/`, `app/**/node_modules/`, `app/tauri/dist/`, `app/engine/build/`, `app/engine/dist/`, `app/proto-slint/target/`; verify with `git check-ignore -v app/vm/out/x.png app/target/x` (repo `.`).
- [ ] T002 {setup} Create the `app/` skeleton from plan.md "Source Code": `app/README.md` (purpose, layout, links to the spec folder, "builds are unsigned" note, how to run `app/vm/*.sh`), empty dirs with `.gitkeep` for `app/shared/golden/`, `app/vm/scenarios/` (repo `.`).
- [ ] T003 {setup} Add a `freeze` dependency group with `pyinstaller>=6.22,<7` to `pyproject.toml` `[dependency-groups]` (not installed by plain `uv sync`); confirm `uv sync` still works and the gate is green (repo `.`).
- [ ] T004 [P] {setup} Create `app/shared/layout.json` with every number of contracts/eq-graph-ui.md (window, regions, plot rect, axis ranges, grid frequencies, point radius, hit radius, handle offsets, colours) — single source for both prototypes and the harness (repo `.`).

---

## Phase 2: Foundational (VM harness core — blocking for every end-to-end check)

**Purpose**: the harness pieces that do not need any new app code; built early so every later
story is verified in the VM. Contract: contracts/vm-harness.md.

- [ ] T005 [P] {harness} Test first: `tests/test_vm_geom.py` — loads `app/shared/layout.json` and checks `app/vm/geom.py` mapping: 20 Hz → plot left edge, 20 kHz → right edge, 1 kHz x, +12/0/−12 dB y, inverse mapping round-trips (freq ±0.5 %, gain ±0.05 dB), channel button centres CH1/CH10, badge centre (test adds `app/vm` to `sys.path`) (repo `.`).
- [ ] T006 [P] {harness} Implement `app/vm/geom.py` (pure Python, stdlib only; CLI `python geom.py point --freq F --gain G`, `channel N`, `badge`, `field freq|gain|q` printing `x y`) to pass T005 (repo `.`).
- [ ] T007 [P] {harness} Test first: `tests/test_vm_packetcheck.py` — feeds synthetic shim logs (lines `    req: e0 a2 …` built with `octapro.protocol.packet` builders, plus `### label` markers and ms timestamps) to `app/vm/packetcheck.py`: (a) counts MATCH / MISMATCH / NO-BUILDER via `scripts/diff_app_capture.py`'s classification, (b) evaluates expectation JSON (`last_eq_band` with ch/band/gain±tol/freq±%/q±tol, `present` packet hex, `absent_addr` e.g. CH0 DSP writes, `addr_for_ch`), (c) returns ScenarioRun.packet_check of data-model.md (repo `.`).
- [ ] T008 [P] {harness} Implement `app/vm/packetcheck.py` (pure logic; imports `scripts/diff_app_capture.py` by path) and `app/vm/check_packets.py` (CLI: `check_packets.py <run_dir> <expect.json>` → writes `packets.txt`, merges data-model.md `ScenarioRun.packet_check` into `summary.json`, exit 1 on failure) to pass T007 (repo `.`).
- [ ] T009 {harness} Add `--ms-timestamps` to `scripts/uhid_shim.py` (log time as `HH:MM:SS.mmm`; default output unchanged) and make `scripts/diff_app_capture.py` / `app/vm/packetcheck.py` accept both formats; extend T007 with a ms-timestamp log (repo `.`).
- [ ] T010 [P] {harness} Implement `app/vm/pixel.py` (sample RGB at x,y from a PNG with stdlib `zlib`/`struct`, no Pillow; `is_close(rgb, hex, tol)`) with test `tests/test_vm_pixel.py` using a tiny generated PNG (repo `.`).
- [ ] T011 [P] {harness} Implement `app/vm/procstat.py` (sample CPU % and RSS of a process tree by root PID or name pattern from `/proc` at 10 Hz for N s → JSON) with test `tests/test_vm_procstat.py` using a fake `/proc` tree in `tmp_path` (repo `.`).
- [ ] T012 {harness} Implement `app/vm/vm.sh start|stop|status` per contracts/vm-harness.md: env `OCTAPRO_VM_DIR` [vendor/vm], `OCTAPRO_VM_SSH_CONFIG`, `OCTAPRO_VM_HOST`, `OCTAPRO_VM_CPUS` [2], `OCTAPRO_VM_RAM` [4096]; QEMU with KVM, `-drive file=$OCTAPRO_VM_DIR/fwlab.qcow2,if=virtio`, user-mode net `hostfwd=tcp:127.0.0.1:2222-:22`, `-display none -daemonize -pidfile $OCTAPRO_VM_DIR/qemu-app.pid`; `start` is a no-op if ssh already answers; `stop` kills only the PID in its own pidfile; never touches other QEMU processes. Self-check: `vm.sh start && vm.sh status && ssh … true` (repo `.`).
- [ ] T013 {harness} Implement `app/vm/sync.sh` (rsync working tree to `~/octapro` in the VM, excludes `.git .venv vendor app/target app/**/target node_modules app/vm/out`) and `app/vm/provision.sh` (network probe first → exit 3 "needs owner: VM has no network"; idempotent apt install of the research.md C12 package list; user-local rustup stable + `rustup component add clippy rustfmt`; uv; `uv sync --group freeze` in `~/octapro`; print versions). Run both against the VM; on exit 3 log `needs-owner` and continue with offline tasks only (repo `.`).
- [ ] T014 {harness} Implement in-VM helpers `app/vm/act.sh` (label → shim log via `sudo tee -a`, xdotool on `:99`, wait `${WAIT:-1.0}`, screenshot `import -window root <run>/NN-<shot>.png`, append to `steps.jsonl`) and `app/vm/run-scenario.sh <name> [--keep]` (host side: refuse when VM down → exit 2 with "run app/vm/vm.sh start"; in VM: new `run_id`, Xvfb `:99` 1600×1000×24, delete stale shim log, start shim as root with `~/octapro/.venv/bin/python scripts/uhid_shim.py --report-descriptor docs/iface4_report_descriptor.bin --replay-table docs/replay_table.json --log <run>/shim.log --ms-timestamps`, wait ≤ 10 s for a new `/dev/hidraw*`, `chmod 666`, run `app/vm/scenarios/<name>.sh`, stop shim/Xvfb, copy `<run>` back to `$OCTAPRO_VM_OUT/<run_id>/<name>/`, run `check_packets.py` on the host, write `summary.json` (data-model.md `ScenarioRun.run_id`, `ScenarioRun.scenario`, `ScenarioRun.target`, `ScenarioRun.steps`, `ScenarioRun.result`)). Add a trivial `app/vm/scenarios/harness-selftest.sh` (xterm showing `uname -a`, one screenshot, no packets expected) and run it (repo `.`).

**Checkpoint**: `app/vm/run-scenario.sh harness-selftest` passes and leaves a screenshot in `app/vm/out/`.

---

## Phase 3: User Story 2 — HID-layer access method for the emulator and Windows (Priority: P1)

**Goal**: `--transport hid` reaches the amp through the OS HID layer (Linux hidraw; Windows hid.dll).

**Independent Test**: offline unit tests with fake backends; `smoke-cli` scenario in the VM reads
and writes through hidraw against the shim.

- [ ] T015 [P] [US2] {py-transport} Test first: `tests/test_transport_oshid.py` — `HidLayerTransport` with an injected fake `HidBackend`: open sends session-open (bytes == `build_session_open()`), `transact` writes `00`+256 bytes and returns the 256 bytes after the report-ID byte, wrong payload length asserts, backend timeout → `TransportTimeout`, no device → `DeviceNotFound`, `device_index` out of range, keepalive interval = USB value, lock held during transact (repo `.`).
- [ ] T016 [P] [US2] {py-transport} Test first: `tests/test_transport_oshid_linux.py` — fake sysfs tree in `tmp_path` with three hidraw nodes (media-key interface with consumer usage page, the vendor `06 00 ff` interface, another VID) → enumeration picks only the vendor one (`uevent` `HID_ID=0003:00008888:00001234`); `HIDIOCGINPUT(257)` ioctl number computed correctly; write/ioctl go through injectable `os_write`/`ioctl` callables; `EIO`/`ETIMEDOUT` → `TransportTimeout` (repo `.`).
- [ ] T017 [P] [US2] {py-transport} Test first: `tests/test_transport_oshid_windows.py` — Windows backend driven through an injected fake `SetupApi`/`HidDll` facade (runs on Linux): picks the interface with caps `UsagePage==0xFF00` and `OutputReportByteLength==257`, falls back to `mi_04` in the path, skips the media-key interface, uses 257-byte buffers with byte 0 = 0 for `HidD_SetOutputReport`/`HidD_GetInputReport`, failure return → `TransportTimeout`/`DeviceNotFound`; module import must not load any DLL on non-Windows (repo `.`).
- [ ] T018 [US2] {py-transport} Implement `src/octapro/transport/oshid.py`: `HidBackend` Protocol (`enumerate() -> list[str]`, `open(path)`, `write_output(data: bytes)`, `get_input(size: int) -> bytes`, `close()`), `HidLayerTransport(KeepaliveMixin)` (open/close/`__enter__`/`__exit__`/`transact`, session-open on open), `default_backend()` choosing Linux or Windows by `sys.platform` (macOS → `UnsupportedPlatform` error with a hint to use `usb`) — pass T015 (repo `.`).
- [ ] T019 [US2] {py-transport} Implement `src/octapro/transport/oshid_linux.py` per research.md C3 (sysfs match on `uevent` + `report_descriptor` usage page `0xFF00`, `os.open(O_RDWR)`, `os.write`, `fcntl.ioctl(HIDIOCGINPUT(257))`) — pass T016 (repo `.`).
- [ ] T020 [US2] {py-transport} Implement `src/octapro/transport/oshid_windows.py` per research.md C3 (ctypes structures for SP_DEVICE_INTERFACE_DATA / detail / HIDD_ATTRIBUTES / HIDP_CAPS; DLLs loaded lazily via `getattr(ctypes, "WinDLL")` only on win32; injectable facade for tests) — pass T017 and `uv run mypy src` on Linux (repo `.`).
- [ ] T021 [US2] {py-transport} Test first then implement config + factory + CLI: extend `tests/test_config.py` and `tests/test_transport_factory.py` (kind `hid` accepted and persisted, `fake` accepted only as override and never saved, Windows path `%APPDATA%\octapro\config.json` via monkeypatched `platform.system`/env, factory returns `HidLayerTransport` for `hid`); then change `src/octapro/config.py` (`TransportKind` per data-model.md `TransportKind`, Windows `config_path`), `src/octapro/transport/__init__.py` (hid; fake hook added in T030), `src/octapro/cli.py` (`--transport usb|ble|hid`, `config set-transport hid`; error text updated), `src/octapro/commands/config_cmd.py` (repo `.`).
- [ ] T022 [US2] {docs} Update `README.md` "Transports" (new `hid` method: when to use it — emulator on Linux, Windows in-box HID; USB stays default; Linux needs no driver change; Windows never needs Zadig/WinUSB) and the module docstrings; mark the Windows path "emulator/wine-verified only, not hardware-verified" (constitution IV/VI) (repo `.`).

**Checkpoint**: Python gate green; US2 offline done. End-to-end proof is the `smoke-cli` scenario
in Phase 4 (T024).

---

## Phase 4: User Story 6 — Automated VM verification with screenshots (Priority: P2, built early)

**Goal**: the harness runs real scenarios end to end and aggregates results.

**Independent Test**: `smoke-cli` (CLI only, no app) passes in the VM with screenshots and a
MATCH-only packet check.

- [ ] T023 [US6] {harness} Write `app/vm/scenarios/smoke-cli.sh` + `smoke-cli.expect.json`: in an xterm on `:99` run `uv run octaproctl --transport hid info`, `read channel 1`, `write eq --channel 1 --band 12 --gain 3 --commit` (use the real CLI option names from `src/octapro/cli.py`), `write mute -c 3 --on --commit`; screenshot after each; expectations: last EQ packet ch1 band 12 gain 3.0 ±0.05, mute packet for ch3 present, no CH0 `0x0a` packet (repo `.`).
- [ ] T024 [US6] {harness} Run `app/vm/sync.sh && app/vm/run-scenario.sh smoke-cli`; fix any hidraw issues found in `src/octapro/transport/oshid_linux.py` with a regression test in `tests/test_transport_oshid_linux.py`; record the result in `progress.sh` (repo `.`).
- [ ] T025 [US6] {harness} Implement `app/vm/run-all.sh` (runs the scenario list `smoke-cli engine-linux engine-wine shell-connect eq-web eq-slint` in order, skipping scenarios whose artefacts do not exist yet with status `skipped`, writes `$OCTAPRO_VM_OUT/<run_id>/summary.md` table scenario → result → screenshots) and `app/vm/build.sh`/`app/vm/check.sh` stubs with the target list of contracts/vm-harness.md (targets added by later tasks); `build.sh` records each target's wall-clock build time and dependency-install time to `metrics/build-times.json` (data-model.md `Measurement.metric` `build_seconds`) for the decision report (repo `.`).

**Checkpoint**: `smoke-cli` PASS with screenshots → US2 + US6 proven together.

---

## Phase 5: User Story 1 — Engine controlled over the JSON-RPC message interface (Priority: P1) 🎯 MVP

**Goal**: `python -m octapro.engine` implements contracts/engine-api.md (api_version 1).

**Independent Test**: golden transcripts against the `fake` transport, offline.

- [ ] T026 [P] [US1] {py-transport} Write `scripts/gen_fake_device.py` (reads `docs/replay_table.json`, extracts the session-open ack, a keepalive response and READ_BLOCK responses for CH0..CH10, writes `src/octapro/transport/fake_device.json` as hex strings) and generate the fixture; include the file in the wheel/PyInstaller data (check `[tool.hatch.build]` includes package data) (repo `.`).
- [ ] T027 [P] [US1] {py-transport} Test first: `tests/test_transport_fake.py` — `FakeTransport` answers session-open, keepalive (volume/source parse via `parse_keepalive_knob_vol`/`parse_keepalive_source`), READ_BLOCK ch1..10 parse with `parse_channel_block`; after `build_eq_band(1, 12, 3.0, 400, 2.0)` a re-read shows band 12 = 400 Hz/+3.0/Q 2.0; same for gain, mute, phase, HPF, LPF, master volume; unknown packets get a generic ack and are recorded in `.sent` (repo `.`).
- [ ] T028 [US1] {py-transport} Implement `src/octapro/transport/fake.py` (`FakeTransport(KeepaliveMixin)`, loads `fake_device.json` via `importlib.resources`, patches block bytes at the offsets documented in `protocol/channel.py`/`eq.py`; records every sent packet) — pass T027 (repo `.`).
- [ ] T029 [P] [US1] {py-engine} Test first: `tests/test_engine_rpc.py` — framing per contracts/engine-api.md "Framing rules": parse error (`id: null`, -32700), invalid request (-32600), unknown method (-32601), bad params (-32602 with `data.field`), > 64 KiB line, one reply per id, events have no id, stdout lines are compact JSON, stderr not used for messages, EOF → clean exit; uses in-memory streams (repo `.`).
- [ ] T030 [US1] {py-engine} Implement `src/octapro/engine/__init__.py`, `rpc.py` (request validation per data-model.md `Request.id` (positive int) and `Request.params` (object), reply/event shapes per `Reply` and `Event`, error mapping table: `DeviceNotFound`→-32002, `TransportTimeout`→-32003, builder `ValueError`→-32004, forbidden→-32005, other transport/OS errors→-32006, unsupported transport→-32007, busy→-32008, not connected→-32001; stdout writer lock) and `__main__.py` (`main()`, args `--log-level`, `--research-log`, logging to stderr only); add `octapro-engine = "octapro.engine.__main__:main"` to `[project.scripts]`; hook `fake` into `src/octapro/transport/__init__.py` as an override-only kind — pass T029 (repo `.`).
- [ ] T031 [P] [US1] {py-engine} Test first: `tests/test_engine_methods.py` — every method of the contract table against `FakeTransport`: `engine.hello` (api_version 1, methods list complete), `device.connect` (state machine of data-model.md "Engine state machine", `event.connection` sequence, `ble` → -32007, connect twice to a different target → -32008), `channel.read` returns data-model.md `ChannelState` fields (`ChannelState.eq` 31 items of `EqBand`, `ChannelState.hpf`/`ChannelState.lpf` as `Crossover` with `Crossover.slope_db_oct` and `Crossover.type` names, `ChannelState.eq_bypass` null), `master.read` (`MasterState`), each write method's `WriteResult` (`WriteResult.applied` quantised per data-model.md `EqBand.gain_db`/`EqBand.q`; `packet_hex` == builder output hex), `dry_run` works while disconnected, out-of-range → -32004 with no packet sent, `ch` 0 or 11 → -32602 with no packet sent (repo `.`).
- [ ] T032 [US1] {py-engine} Implement `src/octapro/engine/serialize.py` (ChannelBlock/MasterBlock → JSON per data-model.md `ChannelState.ch`, `ChannelState.gain_db`, `ChannelState.delay_ms`, `ChannelState.muted`, `ChannelState.phase_inverted`, `ChannelState.speaker_type`, `ChannelState.hpf`, `ChannelState.lpf`, `ChannelState.eq`, `ChannelState.eq_bypass` (null), `ChannelState.raw_hex` (only with `include_raw`), and `MasterState.volume_db`, `MasterState.preset_slot`, `MasterState.noise_gate_db`, `MasterState.firmware`; unknown slope/type bytes → `"unknown:<hex>"` + `warn_unknown`; write replies per `WriteResult.sent`, `WriteResult.applied`, `WriteResult.packet_hex`; `device_count` per data-model.md "Engine state machine" notes) and `src/octapro/engine/methods.py` (method table calling only existing builders/parsers listed in contracts/engine-api.md; validation of `EqBand.band`, `EqBand.freq_hz`, `EqBand.gain_db`, `EqBand.q`, `Crossover.freq_hz`, `Crossover.slope_db_oct`, `Crossover.type` per data-model.md happens in the builders — the engine only checks types/`ch` 1..10) — pass T031 (repo `.`).
- [ ] T033 [P] [US1] {py-engine} Test first: `tests/test_engine_poller.py` — with `FakeTransport` and a fake clock: keepalive sent every `keepalive_interval_s` under the transport lock; `event.knob` (data-model.md `KnobEvent`, `KnobEvent.source_name` mapping) emitted once on subscribe and only on change; three consecutive timeouts → `event.connection {state:"disconnected", reason:"timeout"}` and transport closed; requests never interleave with a keepalive (repo `.`).
- [ ] T034 [US1] {py-engine} Implement `src/octapro/engine/poller.py` (events per data-model.md `KnobEvent.volume_db`, `KnobEvent.knob_step`, `KnobEvent.knob_exact`, `KnobEvent.source`, `KnobEvent.source_name`) and wire `events.subscribe`/connect/disconnect to it (the engine does not call `start_keepalive()`; the poller replaces it) — pass T033 (repo `.`).
- [ ] T035 [US1] {py-engine} Test first then implement golden transcripts: `tests/golden/engine/hello_connect_read.jsonl`, `eq_writes.jsonl` (incl. the live-captured band 18 +6 dB packet), `errors.jsonl`, `events.jsonl` in the `> `/`< ` format of contracts/engine-api.md; `tests/test_engine_golden.py` replays each against a subprocess `python -m octapro.engine` (fake transport, deterministic engine_version/firmware placeholders allowed only where the contract says so) and compares line by line (repo `.`).

**Checkpoint**: Python gate green; quickstart.md §1 engine command works with `fake`.

---

## Phase 6: User Story 3 — Engine packaged as one small self-contained program (Priority: P1)

**Goal**: frozen engine for Linux and Windows, measured.

**Independent Test**: frozen engine answers `engine.hello` with no Python installed; metrics JSON written.

- [ ] T036 [P] [US3] {py-packaging} Test first: `tests/test_engine_smoke_client.py` — `app/engine/smoke_client.py` (stdlib only; `--engine CMD…`, `--transport`, `--script default|metrics`) driven against `python -m octapro.engine` with `fake`: runs hello/connect/channel.read/eq.set_band/channel.set_mute/shutdown, prints one line per step, exit 0; `--json-out` writes timings (repo `.`).
- [ ] T037 [US3] {py-packaging} Implement `app/engine/smoke_client.py` to pass T036 (repo `.`).
- [ ] T038 [US3] {py-packaging} Write `app/engine/octapro-engine.spec` (PyInstaller one-dir, entry `octapro.engine.__main__:main`, data `octapro/transport/fake_device.json`, excludes `bleak typer scapy capstone pefile pytest`, `strip=True` on Linux, `upx=False`) and `app/engine/build.sh` (`uv run --group freeze pyinstaller … --distpath app/engine/dist --workpath app/engine/build`; also `--onefile` variant into `dist-onefile/` when `ONEFILE=1`); add `engine-linux` to `app/vm/build.sh`; build in the VM and run `smoke_client.py --engine app/engine/dist/octapro-engine/octapro-engine --transport fake` in the VM, once normally and once under `env -i PATH=/usr/bin:/bin` with no python on that PATH and a check that `ldd` resolves `libpython*` inside the dist dir (proves US3 AS1 "no installed runtime") (repo `.`).
- [ ] T039 [P] [US3] {py-packaging} Test first then implement `app/engine/measure.py` + `tests/test_engine_measure.py`: measures `size_disk_bytes`, `size_tgz_bytes`, `first_reply_ms` (median of 5 runs of hello), `rss_kb` (from `/proc/<pid>/status` VmRSS after hello) and writes data-model.md `Measurement` records (`Measurement.metric`, `Measurement.unit`, `Measurement.environment`) to `metrics/engine-<os>.json`; the test runs it against `python -m octapro.engine` with a tiny fake dist dir (repo `.`).
- [ ] T040 [US3] {py-packaging} Write `app/engine/build-windows-wine.sh` (in the VM: prefix `~/.wine-engine` win64; download and silently install Windows CPython 3.11 x64 (`/quiet InstallAllUsers=0 PrependPath=0`), `pip install --no-deps <repo>` then `pip install pyusb rich pyinstaller==<same major>`, run PyInstaller with the same spec → `app/engine/dist-win/octapro-engine/octapro-engine.exe`); add `engine-windows` to `app/vm/build.sh`; build in the VM. If downloads fail → `needs-owner` (repo `.`).
- [ ] T041 [US3] {harness} Write `app/vm/scenarios/engine-linux.sh`/`.expect.json` and `engine-wine.sh`/`.expect.json` (xterm shows `smoke_client.py --transport hid` against the frozen Linux engine / `wine …\octapro-engine.exe`; expectations: hello ok, channel 1 read, EQ ch1 band 12 packet MATCH, mute ch3 present, no CH0 DSP packet); run both via `run-scenario.sh`; fix Windows backend issues found under wine with regression tests in `tests/test_transport_oshid_windows.py` (repo `.`).
- [ ] T042 [US3] {py-packaging} Run `app/vm/measure.sh engine` (implement this target: runs `measure.py` in the VM for the one-dir and one-file builds) and copy `metrics/engine-linux.json` into `app/vm/out/<run_id>/metrics/`; check SC-002 (< 1000 ms, < 40 MB) and record the numbers in `progress.sh` (repo `.`).
- [ ] T043 [P] [US3] {docs} Document in `app/README.md` "Engine": build commands for Linux, Windows (under wine) and macOS (`uv run --group freeze pyinstaller app/engine/octapro-engine.spec` on a Mac; not run in this feature), the measured sizes, and that the Windows/macOS engines are unverified on real hardware (repo `.`).

**Checkpoint**: frozen engine works on Linux and under wine against the shim; metrics recorded.

---

## Phase 7: User Story 4 — App shell starts, connects and shows the original look (Priority: P2)

**Goal**: Tauri 2 shell + shared Rust engine-client.

**Independent Test**: `shell-connect` scenario in the VM.

- [ ] T044 [US4] {rust-client} Create the Cargo workspace `app/Cargo.toml` (members `crates/engine-client`, `crates/eq-math`, `tauri/src-tauri`, `proto-slint`; shared `[workspace.dependencies]` serde/serde_json/thiserror; `[profile.release] lto = true, codegen-units = 1, strip = true, opt-level = "s"`) and empty member crates so `cargo metadata` works; add `app/rust-toolchain.toml` (stable + clippy + rustfmt); fill `app/vm/check.sh` with `cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace` (repo `.`).
- [ ] T045 [P] [US4] {rust-client} Test first: `app/crates/engine-client/tests/client.rs` — against a scripted fake engine (a tiny Rust test binary or `python3 -c` script emitting canned lines): hello + api_version check (mismatch → `Error::ApiMismatch`), id pairing with out-of-order events, timeouts per request, non-JSON stdout line ignored and logged, engine exit → `Event::EngineExited`, **restart-once** policy (second exit → no restart), shutdown sends `engine.shutdown` then kills after 2 s (repo `.`).
- [ ] T046 [P] [US4] {rust-client} Test first: `app/crates/engine-client/tests/coalesce.rs` — coalescing writer for `eq.set_band`: latest value wins per `(ch, band)`, ≤ 1 send per 33 ms per key (fake clock), final value always flushed on `flush(ch, band)` (mouse up), different keys independent (repo `.`).
- [ ] T047 [US4] {rust-client} Implement `app/crates/engine-client/src/{lib.rs,rpc.rs,process.rs,coalesce.rs,types.rs}` (serde types for every method/event of contracts/engine-api.md and data-model.md shapes; engine path from `OCTAPRO_ENGINE` env or `<exe_dir>/engine/octapro-engine[.exe]`) — pass T045/T046 (repo `.`).
- [ ] T048 [US4] {tauri} Scaffold `app/tauri/` per plan.md (Vite + TypeScript, no UI framework; `package.json` scripts `dev`, `build`, `typecheck`, `test` (vitest); `src-tauri/tauri.conf.json` window 1280×800 non-resizable, title "OctaPro (prototype A)", CSP without remote origins, `bundle.resources` mapping `../../engine/dist/octapro-engine/` → `engine/`; `capabilities/default.json` with only the app's own commands/events); commit `package-lock.json`; extend `app/vm/check.sh` with `npm ci && npm run typecheck && npm test` in `app/tauri` (repo `.`).
- [ ] T049 [US4] {tauri} Implement `app/tauri/src-tauri/src/main.rs`: spawn engine via `engine-client` on startup, `engine.hello`, `device.connect` with `OCTAPRO_TRANSPORT` (default `usb`), `events.subscribe`, forward engine events as Tauri events, commands `engine_call(method, params)` and `eq_set_band_coalesced(...)` / `eq_flush(ch, band)`; on window close → `engine.shutdown`; restart-once surfaced as events (repo `.`).
- [ ] T050 [P] [US4] {web-ui} Test first: `app/tauri/tests/layout.test.ts` — `layout.ts` reads `app/shared/layout.json` (imported at build time) and returns badge/channel/graph rectangles equal to the contract values; `badge.ts` state → text/colour (`Connected` green / `Disconnect` red) (repo `.`).
- [ ] T051 [US4] {web-ui} Implement `app/tauri/src/{main.ts,engine.ts,layout.ts,badge.ts,theme.css}` and `index.html`: top bar with title and badge at the contract position, channel selector placeholder, status line with engine/api version and last error, dark charcoal/green theme from contracts/eq-graph-ui.md "Look" (our own colours; no vendor assets) — pass T050 (repo `.`).
- [ ] T052 [US4] {harness} Add `tauri` to `app/vm/build.sh` (`npm ci && npm run tauri build -- --bundles deb` + raw release binary; artefacts to `app/vm/out/<run_id>/artefacts/`) and write `app/vm/scenarios/shell-connect.sh`/`.expect.json`: launch with `OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE=<frozen engine> WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`; screenshot; badge pixel green within 3 s; kill shim → badge red; restart shim → green after reconnect; `pkill -f octapro-engine` → engine restarted once, badge green; close window (`xdotool windowclose`) → no `octapro-engine` process within 3 s. Build in the VM and run the scenario (repo `.`).

**Checkpoint**: `shell-connect` PASS with screenshots.

---

## Phase 8: User Story 5 — Interactive EQ graph in both UI technologies (Priority: P2)

**Goal**: prototype A (web canvas in Tauri) and prototype B (Slint) implementing
contracts/eq-graph-ui.md identically.

**Independent Test**: `eq-web` and `eq-slint` scenarios in the VM.

- [ ] T053 [P] [US5] {py-curve} Test first: `tests/test_response_curve.py` — `octapro.protocol.response`: flat EQ → 0 dB everywhere; single peaking band +6 dB @1 kHz Q 1 → +6.0 dB at 1 kHz (±0.01) and symmetric on log axis; RBJ peaking formula at fs 48 kHz; HPF/LPF magnitudes at fc: Butterworth −3.01 dB, Linkwitz-Riley (even orders) −6.02 dB, Bessel −3.01 dB (normalised to −3 dB at fc), slopes asymptotically `(code+1)*6` dB/oct; odd-order LR drawn as Butterworth (research.md C7) (repo `.`).
- [ ] T054 [US5] {py-curve} Implement `src/octapro/protocol/response.py` (pure, stdlib `math`/`cmath`; `channel_response_db(bands, hpf, lpf, freqs, fs=48000)`) — pass T053; write `scripts/gen_eq_golden.py` producing `app/shared/golden/eq_curve.json` (≥ 6 configurations incl. all three filter types and slopes 12/24/48, 200 log-spaced freqs) and commit the generated file (repo `.`).
- [ ] T055 [P] [US5] {rust-client} Test first then implement `app/crates/eq-math` (`tests/golden.rs` compares against `app/shared/golden/eq_curve.json` within 0.01 dB; `tests/axis.rs` checks freq↔x and gain↔y against `app/shared/layout.json`) in `app/crates/eq-math/src/lib.rs` (repo `.`).
- [ ] T056 [P] [US5] {web-ui} Test first: `app/tauri/tests/eq-math.test.ts` (golden file within 0.01 dB) and `app/tauri/tests/eq-graph.test.ts` (hit-testing radius 10 with highest band winning ties, drag → gain snapped to 0.1 dB and clamped per data-model.md `EqBand.gain_db`, horizontal drag → freq rounded to 1 Hz and clamped per `EqBand.freq_hz`, wheel → Q ×/÷ 1.1 snapped and clamped per `EqBand.q`, arrow-key steps of contracts/eq-graph-ui.md, typed out-of-range values clamped, click without move → no write, ◀/▶ band selection wraps 31→1) (repo `.`).
- [ ] T057 [US5] {web-ui} Implement `app/tauri/src/eq-math.ts`, `app/tauri/src/eq-graph.ts` (single `<canvas>` with DPR scaling, grid/labels/curve/points/Q handles/EQ PASS overlay per contracts/eq-graph-ui.md, curve includes HPF/LPF read-only, edits only the selected channel — no link/bridge), readout fields, CH1–CH10 selector calling `channel.read`, writes via `eq_set_band_coalesced` + `eq_flush` on mouse up, adopt `WriteResult.applied` (data-model.md), reconnect → re-read without replay — pass T056 (repo `.`).
- [ ] T058 [US5] {web-ui} Implement `app/tauri/src/metrics.ts` + Rust side: when `OCTAPRO_METRICS_FILE` is set, append `{"event":"ready","t_ms":…}` after the first draw with device data and `{"event":"frames",…}` per second while dragging, plus `{"event":"release","t_wall_ms":…}` on mouse up (research.md C11); vitest for the frame counter (repo `.`).
- [ ] T059 [US5] {slint} Implement prototype B in `app/proto-slint/` (`Cargo.toml` with `slint` features `renderer-software`, `backend-winit`; `build.rs`; `ui/app.slint` with top bar, badge, CH selector, graph area, readout, status line; `src/graph.rs` builds Path commands for grid/curve from `eq-math` and positions band points; `src/main.rs` uses `engine-client` exactly like the Tauri shell incl. coalescing, restart-once, metrics hooks of research.md C11; curve includes the channel's HPF/LPF read-only (FR-016) and edits only the selected channel, no link/bridge (FR-016a); band selector ◀/▶ + number field of contracts/eq-graph-ui.md; window 1280×800 fixed; `SLINT_BACKEND=winit-software` default) with unit tests in `app/proto-slint/src/graph.rs` (`#[cfg(test)]`: point positions, hit-testing, drag/wheel/arrow value rules identical to T056) (repo `.`).
- [ ] T060 [US5] {harness} Add `slint` to `app/vm/build.sh` (`cargo build --release -p proto-slint`, copy binary + frozen engine to artefacts) and write `app/vm/scenarios/eq-common.sh` (shared steps of contracts/vm-harness.md "eq-web / eq-slint" using `geom.py` coordinates: open → select band 12 → drag up 3 dB → drag band 20 right 1/3 octave → wheel ×3 on band 5 → click readout gain field, type −4.5, Enter → click CH5 → drag band 8 down 6 dB; screenshot after each), `eq-web.sh`, `eq-slint.sh` (launch commands) and `eq.expect.json` (tolerances of the contract; CH5 packets use addr `0x05b7`; no CH0 packet; all writes MATCH) (repo `.`).
- [ ] T061 [US5] {harness} Build `tauri` and `slint` in the VM (one at a time; `cargo clean -p` between if free disk < 3 GiB) and run `eq-web` and `eq-slint`; fix defects with regression tests in the matching unit test files; both PASS with screenshots (repo `.`).

**Checkpoint**: both prototypes PASS the same scenario with the same expectations.

---

## Phase 9: User Story 7 — Decision report for the owner (Priority: P3)

**Goal**: measured comparison and recommendation.

**Independent Test**: report numbers trace to metrics files; screenshots referenced exist.

- [ ] T062 [P] [US7] {harness} Write `app/vm/scenarios/metrics-web.sh` and `metrics-slint.sh` and the `proto-web`/`proto-slint` targets of `app/vm/measure.sh`: 5 cold launches (start_to_ready from process start to the `ready` metrics line), idle 10 s (procstat CPU/RSS of shell + WebKit helpers + engine), 10 s scripted drag loop on band 12 (fps from `frames` lines, RSS/CPU), `release_to_packet_ms` = shim ms timestamp of the last EQ packet − `release` wall time; bundle sizes (`.deb`, raw binary, frozen engine dir, tgz of shell+engine) → data-model.md `Measurement` records in `metrics/proto-web.json` / `metrics/proto-slint.json` with `Measurement.environment` filled (repo `.`).
- [ ] T063 [P] [US7] {report} Test first then implement `app/vm/report.py` + `tests/test_vm_report.py`: given metrics JSON files and a run folder, renders the markdown tables (side by side: bundle size, engine size, start_to_ready, rss idle/drag, cpu idle/drag, fps, release→packet, each with target from spec SC-002..005 and pass/fail, source file per number) between `<!-- metrics:begin -->`/`<!-- metrics:end -->` markers of `decision-report.md`, leaving the narrative untouched (repo `.`).
- [ ] T064 [US7] {report} Run `measure.sh proto-web`, `measure.sh proto-slint` in the VM (one at a time), then create `specs/001-desktop-app-foundation/decision-report.md`: metrics tables via `report.py`, screenshot list (relative paths in `app/vm/out/<run_id>/…`, not committed), visual faithfulness vs the original (in words), build effort per OS (deps, build time measured in the VM, Windows/macOS notes), licence notes (Slint royalty-free/GPLv3 vs MIT repo; Tauri MIT/Apache), risks, recommendation, and the explicit question to the owner (web or Slint) (repo `.`).

**Checkpoint**: report complete; every number cites a metrics file.

---

## Phase 10: Polish & Cross-Cutting Concerns

- [ ] T065 {harness} Run the full sequence from a clean VM state: `vm.sh start`, `sync.sh`, `build.sh all`, `check.sh`, `run-all.sh`; all scenarios PASS; `summary.md` lists screenshots for the owner (repo `.`).
- [ ] T066 {docs} Constitution IV docs sync: update CLAUDE.md "Project Layout" (add `src/octapro/engine/`, `transport/oshid.py`, `oshid_linux.py`, `oshid_windows.py`, `fake.py`, `protocol/response.py`, the `app/` tree, new tests and scripts) and the transport line of its protocol cheat-sheet (`--transport hid`), and PROTOCOL.md "Transport" (OS HID-layer path: hidraw for the emulator, Windows `hid.dll` with 257-byte buffers, not hardware-verified). Do **not** touch the CLAUDE.md Autoflow section or `.specify/memory/constitution.md` (owner amendment, plan.md "Waits for the owner") (repo `.`).
- [ ] T067 [P] {docs} Finish `app/README.md` (layout, prerequisites, every harness command, outputs, env vars, known VM gotchas from research.md C12, unsigned-build note, follow-up features list from plan.md) and add a short "Desktop app (prototype)" pointer section to `README.md` (repo `.`).
- [ ] T068 [P] {docs} Public-repo review of the whole branch diff (`git diff chore/speckit-setup...HEAD` + untracked files): no personal data, no `vendor/` content, no screenshots/logs committed, no VM host/IP/key, wording rule; record what was checked in `specs/001-desktop-app-foundation/decision-report.md` "Publication check" section (repo `.`).
- [ ] T069 {docs} Final gates: Python gate on the host, `app/vm/check.sh` in the VM, `quickstart.md` steps 1–3 re-run; log `done` with `progress.sh` and stop — **no push, no PR**: the owner reviews screenshots and the decision report first (plan.md "Waits for the owner") (repo `.`).

---

## Dependencies & Execution Order

- Phase 1 → Phase 2 (harness core) → **US2** (Phase 3) → **US6** smoke (Phase 4) → **US1**
  (Phase 5) → **US3** (Phase 6) → **US4** (Phase 7) → **US5** (Phase 8) → **US7** (Phase 9) → Polish.
- US2 before US1 on purpose: the VM end-to-end path (hidraw) must work before the engine is
  tested end to end; the engine itself is tested offline with `fake` and does not need US2 code.
- US3 needs US1. US4 needs US3 (frozen engine) and T044–T047. US5 needs US4 (shell) and T053–T055.
  US7 needs US5. T014 (run-scenario) is needed by every scenario task.
- Python-side work (T015–T043, T053–T054) lands before any UI prototype task (T048+), as required.

### Parallel opportunities

- Phase 2: T005/T006, T007/T008, T010, T011 are independent files.
- US2: T015, T016, T017 tests in parallel; then T018 → T019/T020 (parallel).
- US1: T026, T027, T029, T031, T033 tests can be written in parallel; implementations follow
  their own tests.
- US3: T036 and T039 in parallel; T043 anytime after T038.
- US4: T045, T046, T050 in parallel after T044.
- US5: T053, T055, T056 in parallel (T055/T056 need T054's golden file — generate it first).
- Heavy builds (T038, T040, T052, T061) and VM scenarios are **never** parallel (4-core host).

### Parallel example (US1)

```text
T027 tests/test_transport_fake.py  |  T029 tests/test_engine_rpc.py  |  T031 tests/test_engine_methods.py
```

## Implementation Strategy

1. **MVP** = Phases 1–5: hidraw transport proven in the VM with screenshots, plus the engine
   tested offline. Stop and log progress.
2. Add US3 (packaged engine, Windows under wine) → measured engine.
3. Add US4 (shell) → `shell-connect` screenshots.
4. Add US5 (both EQ graphs) → `eq-web`/`eq-slint` screenshots.
5. Add US7 → decision report; polish; hand over to the owner for approval. Never push.
