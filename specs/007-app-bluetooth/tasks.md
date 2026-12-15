# Tasks: Bluetooth in the desktop app (feature 007)

Rules: tests first in each task (write them, see them fail, then implement); one commit per task
(Conventional Commits, `git -c user.name=nikakoy -c user.email=nikakoy131@users.noreply.github.com
commit`, trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`); never push or tag
(root agent only); do not commit the churn in `src/octapro/_version.py`; one heavy job at a time
(4 cores). Python gate after every task: `uv run ruff check src tests && uv run mypy src && uv run
pytest`; app gate (`app/vm/check.sh`) after every task touching `app/`. No real BLE address
anywhere: fixtures and examples use `00:00:5E:00:53:xx`. No test sleeps for real: use
`VirtualClock`. Progress from the main checkout:
`.specify/scripts/bash/progress.sh 007-app-bluetooth task-done "T0NN: <plain sentence>"`.

Order: Phase 1 (T001-T010) is Python only and keeps the app working (api 1 clients are updated in
T011-T013, so T007 also updates the Rust `API_VERSION` constant and the shell's hello check to keep
the app gate green). Phases 2-3 depend on Phase 1; Phase 4 can run after T008; Phase 5 needs all.

## Phase 1: Python core (engine, transports, simulation)

- [x] T001 (frame) Pure reassembler and validation (FR-006). Tests first in
      `tests/test_ble_frame.py`: `expected_reply()` classifies every builder (READ_BLOCK and the
      CMD 0x04 queries at `0x00b0` = read, all others incl. session open = write); chunking at
      MTU 23/185/247 for a channel block, master block and a firmware reply; ACK frames
      interleaved anywhere are ignored; a frame for another request (other channel addr, other
      dlen, an `e0 a2` echo of a write) is discarded as stale and counted; junk before `e0 a2`
      resyncs; a duplicated chunk inside a channel block fails `channel_trailer_ok`;
      `expired()` after the timeout with a partial buffer. New
      `tests/test_protocol_length_field.py`: for every builder in `protocol/packet.py`,
      `u16_LE(pkt[2:4]) + 4` == meaningful length (checksum position per PROTOCOL.md; CMD 0x04 =
      8). Trailer check: `channel_trailer_ok` holds for all channel blocks of
      `src/octapro/transport/fake_device.json` and every channel READ_BLOCK response in
      `docs/replay_table.json`; if any real block fails, stop and downgrade (research R1: warning
      only) and record it in research.md. Then implement `Reassembler`, `expected_reply()`,
      `channel_trailer_ok()` in `src/octapro/transport/ble_frame.py` (existing helpers kept).
- [x] T002 (amp state) `AmpState` recomputes the channel-block trailer after every write it
      applies (fake and uhid shim stay consistent with the real device). Tests first in
      `tests/test_amp_state.py` (after gain, EQ, mute, routing writes `channel_trailer_ok` is
      true) and `tests/test_uhid_shim_state.py` (shim served block still passes). Files:
      `src/octapro/transport/amp_state.py`.
- [x] T003 (clock + sim) `src/octapro/transport/linksim.py`: `SimClock`/`RealClock`/
      `VirtualClock`, `LinkProfile.parse()` (all fields of FR-011, errors for unknown keys,
      `str()` round trip), `LatencyTransport` (latency + jitter from a seeded RNG, drop -> raises
      `TransportTimeout` after the provided timeout while the inner transport did receive the
      packet, `late` delivers the lost reply into the next transaction, `stall_at/stall_ms`,
      `disconnect_at` -> raises the lost exception), `BleSimTransport` (kind `ble-sim`, AmpState
      via `FakeTransport`, BLE frames chunked at `mtu-3` through `Reassembler`, writes answered by
      a simulated GATT acknowledgement plus `ee bb` frames only, faults `echo`, `gap_stall` (read
      started < 80 ms after the previous operation stalls mid-reassembly), `slow_ack_ms`, `dup`,
      `drop_chunk`, fixed `scan()` list per contracts/engine-api.md). Tests
      first in `tests/test_linksim.py`: same seed = same timings, virtual time advances without
      sleeping, every fault observable, ble-sim responses equal fake responses after
      normalisation, write-guard tests (`tests/test_write_guard.py`) also pass over ble-sim.
- [x] T004 (ble transport) `src/octapro/transport/ble.py` (FR-006, research R12): uses
      `Reassembler`; writes complete when `write_gatt_char(..., response=True)` returns and return
      the synthetic ACK (fixes the CLI write path that today waits 5 s for a reply that never
      comes); reads wait for the frame; `timeout_provider` hook (CLI default 8 s); 80 ms minimum
      gap between operations under the lock; drain 300 ms after a timeout;
      `disconnected_callback` -> `on_lost`; `close()` calls `stop_notify`; `mtu` property with a
      warning below 185; long-write warning; bleak
      exception mapping to new `BleUnavailable`, `AdapterOff`, `PermissionDenied` in
      `src/octapro/errors.py`. Tests first in new `tests/test_ble_transport.py` with a stub
      `bleak` module injected into `sys.modules` (fake client delivering notifications on the
      loop thread): read; write completes on the acknowledgement without any frame; a stray echo
      during a write is ignored; two operations issued back to back start >= 80 ms apart
      (virtual clock); stale late frame after a timeout is not returned to the next request;
      mtu 23 warns; reconnect does not double notifications, each exception class maps
      correctly, address shown in logs only as the last 2 octets. `pyproject.toml`: `ble =
      ["bleak>=3.1,<4"]`.
- [x] T005 (health) `src/octapro/engine/linkhealth.py` (FR-005, FR-007, FR-008, FR-009). Tests
      first in `tests/test_engine_linkhealth.py`, table-driven: EWMA/p95/max over 64 samples for
      op and block classes; op boundaries 599/600/1999/2000 ms and block 1199/1200/3999/4000 ms;
      level = worse class and `rtt_ms`/`level_class` follow it; hysteresis (falls only after 3
      samples below 0.8 x the lower threshold); a single 5 s spike on a 150 ms link gives slow,
      not very slow, and decays; stalled at max(5 s, 2 x class EWMA) and cleared by a reply;
      timeout clamp (8 s floor, 20 s ceiling, 20 s before 5 samples, per class); heartbeat
      interval (USB a515 max(0.45 s, 2 x op EWMA) cap 10 s; BLE master read max(3 s, 3 x block
      EWMA) cap 15 s); loss: BLE needs 2 failures in a row and 30 s without a valid reply, a
      single timeout never loses; USB 3-timeouts rule unchanged; `LinkLog` keeps 300 lines and
      shortens addresses.
- [x] T006 (scheduler) `src/octapro/engine/scheduler.py` (FR-004). Tests first in
      `tests/test_engine_scheduler.py` using `step(now)`: P0 overtakes queued P2 reads; FIFO
      within a priority; a read submitted after a write runs after it; `cancel` answers
      `CANCELLED` only for queued jobs; `fail_all` empties the queue with `NOT_CONNECTED`;
      heartbeat never queued twice, skipped while writes are queued/in flight and after recent
      traffic; over BLE the heartbeat job is a master READ_BLOCK, over USB the a515 keepalive;
      queue depth stays bounded in a simulated drag (one P0 job per key at a time is the
      client's job; the scheduler creates no jobs itself beyond the heartbeat).
- [x] T007 (engine wiring) api 2 (FR-003, FR-004, FR-005): `src/octapro/engine/__init__.py`
      (`API_VERSION = 2`), `rpc.py` (engine-local vs device dispatch, replies from the worker, new
      error codes -32010..-32013), `methods.py` (scheduler + linkhealth around `_xact`,
      `link.stats`, `link.log`, `event.link` topic `link`, `requests.cancel`, `channel.read
      priority`, `channel.read_all` as per-channel P2 jobs, poller logic as the P3 heartbeat job
      with knob events from the master read over BLE, both loss rules), `poller.py` (knob parsing kept), `serialize.py`. Update the golden transcripts in
      `tests/golden/engine/*.jsonl` (api_version 2, transports) and
      `tests/test_engine_{rpc,methods,poller,golden,dialogs,smoke_client}.py`; new tests: an
      out-of-order reply transcript, `device.status` answered while a slow read runs, cancel.
      Keep the app gate green: `app/crates/engine-client/src/lib.rs` `API_VERSION = 2`,
      `app/tauri/src/connection.ts` hello check `!== 2`, `selftest.rs` expectation, fake_engine.
- [x] T008 (engine ble) BLE and simulation in the engine (FR-001, FR-002, FR-010, FR-011):
      factory kinds `ble` (address param / remembered / name) and `ble-sim`; `LatencyTransport`
      applied when `OCTAPRO_LINK_SIM` / `--link-sim` is set (refused for `usb`/`ble` with
      `FORBIDDEN`); `ble.scan` on its own thread (`BUSY` when BLE connected); `settings.get/set`;
      `hello.ble` via lazy import (`available/backend/error`) and `hello.link_sim`;
      `src/octapro/config.py` Windows path + legacy fallback + `app.transport` section (unknown
      keys preserved). Tests first: new `tests/test_engine_ble.py` (stub bleak: scan sorting and
      `is_octapro`, connect with/without address, each error code, scan BUSY, hello.ble when
      bleak is missing -> available false with the error), `tests/test_config.py` (Windows path
      via monkeypatched platform, legacy read, app section round trip, CLI `transport` untouched
      by `settings.set`), `src/octapro/engine/__main__.py` `--link-sim` parse test.
- [x] T009 (latency acceptance) New `tests/test_engine_latency.py`: full engine (EngineCore +
      scheduler + linkhealth) on `VirtualClock` over `LatencyTransport(fake)` and `ble-sim`, at
      0.4 s, 3 s, 10 s with +-30 % jitter and 5 % drops (fixed seeds): progressive read completes
      (master + 10 channel replies, in order, each timestamped, >= 80 ms between BLE operations);
      `event.link` level sequence as in research R3; over ble-sim every write completes on the
      acknowledgement (no 8 s wait) and no `a515` is ever sent; the `gap_stall` fault never fires
      with pacing on and does fire in a control run with pacing disabled; a simulated 2 s drag through the real Rust-equivalent rule (one in flight
      per key, implemented as a tiny test helper) sends <= ceil(2 s / RTT) + 2 gain packets with
      the final value last; no `disconnected` at 10 s; `disconnect_at` -> `disconnected` within
      30 s + one heartbeat interval; stale frames counted, never decoded; USB(fake) without a
      profile produces the same packets as before (compare with the golden read sequence).
- [x] T010 (protocol docs) PROTOCOL.md: length-field observation (with the builder table),
      channel-block trailer checksum (fixture + replay table evidence, BLE.md cross-reference),
      BLE write semantics (writes get only ACK frames; complete on the GATT acknowledgement);
      docs/findings/BLE.md: correct the sentences implying `octaproctl --transport ble write ...`
      and the master-volume "readback" hex were verified replies (mark historical), add a
      "Desktop app" section (timeouts 8..20 s, 80 ms pacing, master-read heartbeat, levels, what is
      unverified) and a note that these numbers come from the owner's field-tested Android app
      (conclusions only, research R12). Docs-only commit; correct any statement these make
      stale (constitution IV).

## Phase 2: Rust client and shell

- [x] T011 (coalescer) `app/crates/engine-client/src/coalesce.rs` in-flight-aware (FR-012,
      FR-014). Tests first (unit tests in the file, explicit `Instant`s): one in flight per key;
      latest held value sent on reply, not sooner than 33 ms after the last send; retry twice on
      TIMEOUT/TRANSPORT_ERROR then failed; newer value replaces a retry; non-retryable fail at
      once; `on_lost` moves in-flight + held to waiting; `resume` sends each waiting key once;
      `expire` after 60 s -> dropped; `drop_all`; `pending_count` in every case.
- [x] T012 (client) `app/crates/engine-client/src/lib.rs`, `types.rs`, `bin/fake_engine.rs`:
      reply-driven coalesced writes, `WriteState` events (`Event::WriteState {key, state,
      pending_count, error}`), `Event::Link`, method timeout classes (FR-015), `cancel(ids)`,
      `write_resume`, `write_drop`, typed `link.stats`; `fake_engine` gets `--latency-ms` and
      `--drop-every N`; the client also exposes `link_log()`. Tests first (integration tests
      against fake_engine): a 3 s latency engine
      never sees more than one in-flight write per key during a 100-value burst; `channel.read`
      at 6 s latency does not time out, nor one queued 90 s behind writes; an engine that goes
      silent is detected by the 30 s silence watchdog (shortened via config in the test) while a
      slow but chatty engine never trips it; write-state sequence pending -> applied.
- [x] T013 (shell) `app/tauri/src-tauri/src/main.rs`: async commands via `spawn_blocking`
      (FR-016) for `engine_call`, `write_flush`; new `write_resume`, `write_drop_user`; forward
      `write-state` and `link` events as `engine-event` kinds; no `drop_pending` on loss;
      `app_config` = `settings.get` + `OCTAPRO_TRANSPORT` override. `selftest.rs`: report gains
      `ble_available`, `ble_backend`; fails unless `api_version == 2` and `ble.available` (an
      env `OCTAPRO_SELFTEST_ALLOW_NO_BLE=1` for local dev engines without the extra). Tests
      first: Rust unit tests for the report shape and the checks; a test that no command used by
      the UI is a synchronous fn that calls the engine (source-level check in
      `tests/test_tauri_capabilities.py` or a Rust test listing the handlers).
- [x] T014 (macOS plist) `app/tauri/src-tauri/Info.plist` with `NSBluetoothAlwaysUsageDescription`
      (FR-025). Test first: new `tests/test_macos_plist.py` (file parses with `plistlib`, key
      present, non-empty, no other privacy keys, no entitlements file referenced in
      `tauri.conf.json`).

## Phase 3: web UI

- [x] T015 (layout) `app/shared/layout.json` (FR-023): `link`, `opt_item_7`, `opt_menu` h 154,
      `dlg_connection` + `dlg_connection_title`, `dlg_connection_close`, `conn_usb`, `conn_ble`,
      `conn_scan`, `conn_row_1..6`, `conn_connect`, `conn_disconnect`, `conn_forget`,
      `conn_copy_log`, `conn_msg`;
      colours `link_good`, `link_slow`, `link_very_slow`, `link_alert_bg`, `link_alert_text`,
      `pending_outline`, `failed_outline`; `deliberate_differences` for `link`, `opt_item_7`,
      `dlg_connection`. Tests first: `tests/test_layout_json.py` (schema, no overlap of `link`
      with other top-bar elements, dialog inside the window, contrast >= 4.5:1 for the four
      indicator colour pairs against `window_bg` / the pill), `app/tauri/tests/layout.test.ts`.
- [x] T016 (link formatter) `app/tauri/src/link.ts` `linkView()` (contracts/link-ui.md). Tests
      first in `app/tauri/tests/link.test.ts`: every row of the state table, ms/s formatting
      (999 ms, 1.0 s, 12 s), singular/plural pending, USB hidden at good and shown at slow,
      `(simulated)`, engine-stuck watchdog after 5 s without `event.link`, bars per level.
- [x] T017 (store + writer) `app/tauri/src/store.ts`, `writer.ts`, `types.ts`, `engine.ts`
      (FR-017, FR-018, FR-019 store part). Tests first in `app/tauri/tests/store.test.ts` and
      `writer.test.ts`: every absolute write has its key (table over all actions), operations
      stay direct; `write_state` updates `pending`; `failed` triggers exactly one rollback read
      of the right channel/master and the status text; BLE verify read (FR-018a): one
      `channel.read` per channel 1 s after its keys are all applied, none over USB, a burst of
      edits on one channel gives one verify read, a mismatch replaces the value and sets "Amp
      shows ...", a field edited again meanwhile keeps its value; edits on unloaded channels are ignored;
      loaded states keep waiting values (overlay); `dropped` count message.
- [x] T018 (connection) `app/tauri/src/connection.ts` (FR-019, FR-020). Tests first in
      `app/tauri/tests/connection.test.ts` with fake timers: master then channels 1..10 with
      `priority: "bulk"`, each dispatched on arrival, "Reading channels n/10"; selecting an
      unloaded channel reads it with normal priority; loss during the read cancels the rest
      (`requests.cancel`); BLE backoff 1/2/4/8/15/15 s, USB 2 s; attempt number shown; user
      disconnect: no retry and `write_drop_user`; `write_resume` only after the reads finished;
      transport from settings.
- [x] T019 (indicator view) `app/tauri/src/views/link-status.ts`, `views/topbar.ts` (mount,
      `BT` device label), pending/failed classes on the mapped controls (strips, main strip, EQ
      table/sliders/graph point, xover panels, delay boxes, route cells), `theme.css`,
      `layout-dump.ts` (link text/level, pending keys). Tests first:
      `app/tauri/tests/link-status.test.ts` (happy-dom: text, class per level, hidden/visible,
      click opens the dialog), `topbar.test.ts`, `strips.test.ts` (pending class after 300 ms,
      removed on applied, failed for 2 s), `dialog-dump.test.ts`.
- [x] T020 (connection dialog) `app/tauri/src/views/dialogs/connection.ts`, `option-menu.ts`
      (item 7), `host.ts` (kind `connection`), store dialog state. Tests first in new
      `app/tauri/tests/connection-dialog.test.ts` and `option-menu.test.ts`: transport ticks,
      Scan busy state, rows sorted with `last used`, tooltip shows only the last 2 octets,
      Connect calls `device.connect` with the address and then `settings.set`, Forget, Copy log
      (calls `link.log`, writes the clipboard, "Log copied (N lines)"), every error code's
      sentence, Escape/Enter/arrow keys.

## Phase 4: build and platforms

- [x] T021 (freeze) `app/engine/octapro-engine.spec` (FR-024): remove `bleak` from `excludes`;
      hidden imports `octapro.transport.ble`, `ble_frame`, `linksim`; per platform
      `collect_submodules("bleak.backends.bluezdbus"|"corebluetooth"|"winrt")` and on Windows
      `collect_submodules("winrt")` + `collect_dynamic_libs("winrt")`.
      `.github/workflows/app-build.yml`, `app-release.yml`: `uv sync --group freeze --extra ble`.
      Tests first: new `tests/test_engine_spec.py` (text checks of the spec), updated
      `tests/test_app_build_workflow.py` and `tests/test_app_release_workflow.py` (extra
      installed before PyInstaller; self-test step unchanged). Local check: freeze on Linux and
      run the frozen engine's `engine.hello` -> `ble.available: true, backend: bluezdbus`
      (record the engine size before/after in research.md).
- [x] T022 (docs) FR-027: `app/README.md` (Bluetooth section: how to connect, per-OS notes
      Linux BlueZ / macOS prompt and where to allow / Windows privacy setting, Windows users can
      connect over Bluetooth, link indicator meaning, simulation switches, unverified list),
      `README.md` "Transports", `CLAUDE.md` (layout lines for the new modules, engine API 2),
      `specs/002-main-mixer-screen/research.md` C7 marked superseded by 007 R5.

## Phase 5: VM scenarios and wrap-up

- [ ] T022b (reconnect resilience) FR-029. Tests first: `tests/test_engine_linkhealth.py`
      (`ConnectionEvents`: causes, uptime, last rtt, time to reconnect, counters, user excluded,
      log lines), `tests/test_linksim.py` (`disconnect_every=20..60` parse, str round trip,
      deterministic drop times from the seed), `tests/test_engine_reconnect.py` (virtual clock,
      repeated drops: store-equivalent client keeps working, no edit lost, counters, one
      `disconnected` event and one `on_lost` per drop, `link.stats.conn`),
      `app/tauri/tests/connection.test.ts` (first attempt 0 s, then 1/2/4/8/15; channels marked
      unloaded on loss; session re-read and `write_resume` after every reconnect over many
      cycles), `connection-dialog.test.ts`, `layout.test.ts`/`test_layout_json.py` (counters
      line). Then implement in `linkhealth.py`, `methods.py`, `linksim.py`, `connection.ts`,
      `store.ts`, the dialog and `layout.json`; contracts and plan updated.

- [ ] T023 (vm harness) `app/vm/scenarios/mixer-common.sh` (`OCTAPRO_LINK_SIM` pass-through,
      `wait_link`, `link_level_is`), `app/vm/packetcheck.py` (`max_writes`, `replayed`, engine
      research-log input for ble-sim), `app/vm/metrics.py` (`input_to_display_ms`). Tests first:
      `tests/test_vm_packetcheck.py`, `tests/test_vm_metrics.py` with recorded sample logs.
- [ ] T024 (vm scenarios) `app/vm/scenarios/link-good.sh`, `link-slow-drag.sh`,
      `link-stall-recover.sh`, `link-drop-replay.sh`, `dialog-connection.sh`,
      `dialog-connection-noadapter.sh` with `.expect.json` (contracts/vm-harness.md); add to
      `run-all.sh`. Test first: `tests/test_vm_expected_dialogs.py` (or a new
      `test_vm_link_scenarios.py`) validating the expect files.
- [ ] T025 (vm run) Host build (`app/vm/build.sh engine` then `tauri`), push artefacts, run
      `app/vm/run-all.sh` (all old and new scenarios) on the VM; review every 007 screenshot
      (indicator text and colour per level, pending counts, dialog, no real address); store the
      run summary for the PR; stop the VM afterwards.
- [ ] T026 (version) App version 0.2.0 (FR-028, research R10): `tauri.conf.json`,
      `app/tauri/package.json` + lock, `app/Cargo.toml` + `Cargo.lock`. Test first:
      `tests/test_app_version.py` expects `0.2.0`. No tag.
- [ ] T027 (review) Full gates (ruff, mypy, pytest, `app/vm/check.sh`); public-repo review of
      the branch diff and untracked files (no real BLE/MAC address, no owner data, no vendor
      material, nothing from the private Android app, no scratch output); spec status stays
      implementing; tick tasks.
- [ ] T028 (root agent) Push the branch; `workflow_dispatch` of `app-build.yml` on the branch:
      Linux, macOS, Windows green, self-test reports `api_version: 2`, `ble.available: true` and
      the backend; record engine and Windows exe sizes in research.md; fix failures with new
      commits. Open the PR (`gh api`), with the VM screenshots/run summary, what was checked and
      what was left out (public-repo rule), and the unverified-on-hardware list; CI green
      (re-run the known macOS flake if needed); squash merge; mark the spec merged; remove the
      worktree. No release tag in this feature (a later release task tags `app-v0.2.0-alpha.1`).

## Coverage

| Requirement | Tasks |
|---|---|
| FR-001 | T004, T008 |
| FR-002 | T008, T020 |
| FR-003 | T007, T008 |
| FR-004 | T006, T007 |
| FR-005 | T005, T007 |
| FR-006 | T001, T004 |
| FR-007, FR-008, FR-009 | T005, T007, T009 |
| FR-010 | T004, T008, T020 |
| FR-011 | T003, T008 |
| FR-012, FR-013, FR-014 | T011, T012 |
| FR-015 | T012 |
| FR-016 | T013 |
| FR-017, FR-018, FR-018a | T017, T019 |
| FR-019 | T017, T018 |
| FR-020 | T018 |
| FR-021 | T016, T019 |
| FR-022 | T020 |
| FR-023 | T015 |
| FR-024 | T021, T013 |
| FR-025 | T014 |
| FR-026 | all test-first parts; T009, T023-T025 |
| FR-027 | T010, T022 |
| FR-028 | T026 |
| FR-029 | T022b, T023-T025 |
| Acceptance 1-6 | T027 (1, 6), T009 (2), T025 (3, 4), T028 (5) |

## Analysis (speckit analyze, 2026-12-15)

Cross-check of spec.md, plan.md, tasks.md, contracts/ and research.md against the constitution.
Findings and what was done:

| # | Severity | Finding | Resolution |
|---|---|---|---|
| A1 | critical | Write completion over BLE: the first draft relied on an `e0 a2` echo of each write; the owner's field-tested Android app shows writes get only ACK frames, so the design (and today's Python `BleTransport`) would wait a full timeout per write | FR-006 rewritten: writes complete on the GATT acknowledgement; echo tolerated as stale; verify read-back (FR-018a); BLE.md correction in T010 |
| A2 | high | Transaction timeout floor 3 s contradicted field evidence (3 s misreported slow acknowledgements as a lost link on the real amp) | floor 8 s, ceiling 20 s (FR-007, R4, T005) |
| A3 | high | No pacing between GATT operations; Android field log shows a reassembly stall when operations run back to back | 80 ms gap in `BleTransport` (FR-006, T004), `gap_stall` fault in ble-sim (T003), acceptance check (T009) |
| A4 | high | BLE heartbeat used the USB `a515` keepalive, never shown to be answered over BLE | BLE heartbeat = master READ_BLOCK every >= 3 s (FR-008, R4); source indicator limit documented |
| A5 | high | A 120 s per-request client watchdog could fire on a legitimate read queued behind many writes on a 10 s link | replaced by a 30 s engine-silence watchdog (FR-015, R4, T012) |
| A6 | medium | Level from short replies only would get no samples over BLE while idle (writes have no reply, heartbeat is a block read) | two RTT classes (op/block) with their own thresholds, level = worse (FR-009, R3, contracts) |
| A7 | medium | Copy-log path for field reports was missing although hardware behaviour stays unverified | `link.log` + "Copy log" in the dialog (FR-005, FR-022, T005/T007/T020) |
| A8 | low | Duplicate API-version edits in T007 and T013 | intended: T007 keeps the app gate green, T013 adds the BLE self-test checks |
| A9 | low | Preset import over BLE takes about a minute and cannot be cancelled | listed as a known limit (spec non-goals) |

Constitution: no violations (no new packet layouts; guards stay in builders; link simulation
refused for real transports; simulated addresses only; nothing copied from the private Android
app, conclusions only, research R12). Every FR maps to at least one task (Coverage table); every
task names its files and its tests.
