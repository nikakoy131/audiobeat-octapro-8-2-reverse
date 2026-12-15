# Implementation Plan: Bluetooth in the desktop app

**Branch**: `007-app-bluetooth` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

## Summary

Reuse the live-verified Python `BleTransport` inside the engine (no Rust BLE stack), and make the
whole chain delay tolerant: a pure BLE reassembler with per-request validation, latency
measurement with adaptive timeouts and link levels, a priority device scheduler in the engine
(engine API version 2), in-flight write coalescing with retry/rollback/replay in the Rust client,
non-blocking Tauri commands, a progressive initial read, a link indicator and a Connection dialog
in the web UI. Everything is proven offline with a deterministic link simulator (`LatencyTransport`
and a `ble-sim` transport) on a virtual clock, and in the VM with screenshots. bleak and its
platform backend ship in the frozen engine on Linux, macOS and Windows (the Windows portable exe
can then reach the amp over Bluetooth). Real-amp numbers from the owner's field-tested Android app
(research R12) set the BLE details: writes complete on the GATT acknowledgement (no protocol
reply), 8 s timeout floor, 80 ms pacing between operations, master-read heartbeat every >= 3 s
instead of `a515`, verify read-back after a write settles. Evidence and thresholds:
[research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.15 (engine, transports, tests); Rust stable (engine-client, Tauri
shell); TypeScript (web UI); bash (VM scenarios).

**Primary Dependencies**: `bleak>=3.1,<4` (now in the frozen engine; pulls `dbus-fast` on Linux,
`pyobjc-framework-corebluetooth` & co. on macOS, `winrt-*` on Windows; wheels exist for 3.15,
research R8). No new Rust crate, no new npm package.

**Testing**: pytest (virtual clock, stub bleak module, ble-sim), `cargo test --workspace`, vitest +
happy-dom, VM scenarios; CI build-only matrix with the extended self-test.

**Constraints**: constitution (public repo, identical protocol, builders only, emulated hardware
only, VM run with screenshots before merge); one transaction at a time on the amp; Linux-only
tests; existing USB behaviour and golden transcripts must stay valid (keepalive spacing aside).

## Constitution Check

| Principle | How this plan complies |
|---|---|
| I Public repo | simulated devices use `00:00:5E:00:53:xx`; addresses only in the per-user config; research log keeps the last 2 octets; nothing from the private Android app |
| II Wording | neutral wording |
| III Quality gate | every task runs the Python gate; app tasks run `app/vm/check.sh`; new behaviour has tests |
| IV Evidence | two new protocol observations (length field, trailer checksum) are backed by the builder table, the fixture and the replay table and go into PROTOCOL.md in the same change set; unexpected frames go through `warn_unknown` |
| V Safe by default | no new packet layouts; guards stay in builders; link simulation refused for real transports |
| VI Emulated only | no hardware; unverified points listed (research R11) |
| VII Delivery | PR, CI green, VM run; no tag in this feature |

No violations.

## Design

### Python core

- `transport/ble_frame.py`: add `Reassembler` (sans-io): `begin(request: bytes, now)`,
  `feed(frame, now) -> bytes | None`, `expired(now) -> bool`, counters (`stale`, `acks`,
  `resyncs`, `bad_trailer`). `expected_reply(request)` classifies: READ_BLOCK ch n -> read
  (dlen per PROTOCOL table, addr `b0 n`); CMD 0x04 queries at `0x00b0` -> read (their dlen);
  everything else -> write (no frame expected; any `e0 a2` frame during a write is stale). Keeps
  `is_ack_frame`,
  `expected_len`, `normalize_response`, `reassemble` for compatibility. New
  `channel_trailer_ok(resp)` (research R1 formula).
- `transport/ble.py`: `_on_notify` feeds the reassembler; `transact()` for a write returns the
  synthetic ACK once `write_gatt_char(..., response=True)` returns, for a read waits for the
  reassembled frame; timeout from a `timeout_provider` (set by the engine; CLI default raised to
  the 8 s floor); `BLE_OP_GAP_S = 0.08` (in `protocol/constants.py`) enforced under the lock;
  drain after a timeout; `disconnected_callback` -> `on_lost` hook; `close()` calls `stop_notify`; `mtu` property
  (`client.mtu_size`); bleak exception mapping to `errors.BleUnavailable`, `AdapterOff`,
  `PermissionDenied` (new in `errors.py`), `DeviceNotFound`, `TransportTimeout`. The CLI uses
  the same transport (its BLE writes stop timing out; default timeout 8 s).
- `transport/linksim.py` (new): `SimClock`, `RealClock`, `VirtualClock`; `LinkProfile.parse()`;
  `LatencyTransport(inner, profile, clock, timeout_provider)`; `BleSimTransport` (kind `ble-sim`,
  AmpState via `FakeTransport`, produces BLE frames, chunks at `mtu-3`, writes answered by a
  GATT acknowledgement and ACK frames only, faults (`echo`, `gap_stall`, `slow_ack_ms`, ...),
  `scan()` with the fixed fake devices).
- `transport/amp_state.py`: recompute channel-block trailer after every applied write.
- `config.py`: Windows path; `AppConfig(transport)` section; load/save keep unknown keys.
- `engine/linkhealth.py` (new): `LatencyMeter`, `level()` (pure, hysteresis state passed in/out),
  `transaction_timeout()` (8..20 s), `heartbeat_interval()` (USB a515 / BLE master read),
  `LossDetector` (BLE: 2 failures + 30 s; USB count rule); `LinkLog` ring buffer (300 lines).
- `engine/scheduler.py` (new): `DeviceScheduler` with priority queue, `submit(job) -> id`,
  `cancel(ids)`, `step(now)` (runs one job), `fail_all(code)`, heartbeat policy (skip while
  writes are queued/in flight or after recent traffic); a thin
  `SchedulerThread` runs `step` in a loop with the real clock.
- `engine/rpc.py`: `serve()` splits engine-local vs device methods; device replies are written by
  the worker through the existing thread-safe `MessageWriter`; new error codes.
- `engine/methods.py`: api 2, `ble`/`ble-sim` in the factory (+ `LatencyTransport` when a profile
  is set), `ble.scan`, `settings.*`, `link.stats`, `link.log`, `requests.cancel`,
  `channel.read priority`,
  `event.link` emission, `hello.ble`/`link_sim`; `Poller` keeps the knob-event parsing but its
  loop becomes the scheduler's P3 heartbeat job (BLE: master read, knob event from its volume);
  `_lost` handles both rules.
- `engine/__main__.py`: `--link-sim`.

### Rust

- `engine-client/src/coalesce.rs`: in-flight-aware `Coalescer` (per key: in-flight seq, held
  value, attempts, waiting-since); `submit`, `on_reply(key, seq, result, now) -> Vec<Action>`,
  `on_lost(now)`, `resume(now)`, `expire(now)`, `drop_all()`, `pending_count()`; pure.
- `engine-client/src/lib.rs`: `API_VERSION = 2`; async reply handling for coalesced writes
  (callback on reply); `WriteState` events on the event channel; method timeout classes and the engine-silence watchdog;
  typed
  `link.stats`; `cancel(ids)`; `fake_engine` bin gains a `--latency-ms` option for client tests.
- `src-tauri/src/main.rs`: async commands (`tauri::async_runtime::spawn_blocking` around the
  client calls); forward `write-state` and `event.link`; `write_resume`, `write_drop` (user
  disconnect only); `app_config` returns `settings.get` + env override. `selftest.rs`: api 2 and
  `ble.available` checks in the report.
- `src-tauri/Info.plist` (new, macOS key only).

### Web UI

- `src/link.ts` (new): `linkView()` pure formatter + thresholds-independent rendering (the level
  comes from the engine).
- `src/store.ts`: `link` stats, `pending: Record<key, state>`, `loaded: boolean[11]`, actions
  `link`, `write_state`, `channel_loading`, `reconnecting`; overlay of waiting values on loaded
  states; edits ignored on unloaded channels.
- `src/writer.ts`: keys for all absolute writes (spec FR-017); operations unchanged; failed ->
  rollback read; BLE verify read per channel after 1 s of quiet (FR-018a), coalesced per channel.
- FR-029: `ConnectionEvents` in `engine/linkhealth.py` (counters, causes, log lines), `link.stats.conn`,
  `disconnect_every` in `linksim.py`, immediate first retry in `connection.ts`, channels unloaded
  on loss, counters in the Connection dialog.
- `src/connection.ts`: progressive read with `priority: "bulk"`, selected channel at normal
  priority, cancel on loss, BLE backoff, `write_resume` after reads, engine-stuck watchdog,
  transport from settings.
- `src/views/link-status.ts` (new), `topbar.ts` (mount it, `BT` device label),
  `views/dialogs/connection.ts` (new; Copy log via `navigator.clipboard` with a textarea
  fallback, no new plugin), `option-menu.ts` (item 7), `host.ts` (dialog kind `connection`); `theme.css` classes `link-*`, `pending`, `failed`.
- `app/shared/layout.json`: elements and colours of spec FR-023.

### Build and CI

- `app/engine/octapro-engine.spec`: drop `bleak` from `excludes`; hidden imports for the new
  modules and the platform backend; winrt on Windows.
- `.github/workflows/app-build.yml` and `app-release.yml`: `uv sync --group freeze --extra ble`.
- `pyproject.toml`: `ble = ["bleak>=3.1,<4"]`; the `freeze` group unchanged otherwise.

### Data flow of one fader drag over a 3 s link

UI input -> store (display updates at once) -> `write_coalesced("gain:2")` -> client sends value
v1 (pending, count 1) -> engine P0 queue -> worker -> LatencyTransport/BLE -> ... user keeps
dragging: values v2..v40 replace the held value -> acknowledgement of v1 after ~3 s (applied v1)
-> client sends v40 -> acknowledged ~3 s later -> applied, count 0 -> 1 s later (BLE) one verify
read of CH2 (P1) confirms -7.0 dB. Two gain packets and one READ_BLOCK on the wire; indicator
`very slow link 3.0 s, 1 change pending` meanwhile.

## Project Structure (touched)

```
src/octapro/errors.py, config.py
src/octapro/transport/ble.py, ble_frame.py, amp_state.py, linksim.py (new), __init__.py
src/octapro/engine/__init__.py, __main__.py, rpc.py, methods.py, poller.py,
    linkhealth.py (new), scheduler.py (new), serialize.py
tests/test_ble_frame.py, test_ble_transport.py (new), test_linksim.py (new),
    test_engine_linkhealth.py (new), test_engine_scheduler.py (new), test_engine_ble.py (new),
    test_engine_latency.py (new), test_protocol_length_field.py (new), test_amp_state.py,
    test_config.py, test_engine_*.py, tests/golden/engine/*.jsonl, test_app_build_workflow.py,
    test_app_release_workflow.py, test_engine_spec.py (new), test_layout_json.py,
    test_macos_plist.py (new), test_vm_*.py, test_app_version.py
app/crates/engine-client/src/coalesce.rs, lib.rs, types.rs, bin/fake_engine.rs
app/tauri/src-tauri/src/main.rs, selftest.rs, Info.plist (new)
app/tauri/src/link.ts (new), store.ts, writer.ts, connection.ts, types.ts, engine.ts, theme.css,
    views/link-status.ts (new), views/topbar.ts, views/dialogs/connection.ts (new),
    views/dialogs/option-menu.ts, views/dialogs/host.ts, layout-dump.ts
app/tauri/tests/link.test.ts, link-status.test.ts, connection-dialog.test.ts (new),
    store.test.ts, writer.test.ts, connection.test.ts, option-menu.test.ts, layout.test.ts
app/shared/layout.json
app/engine/octapro-engine.spec; .github/workflows/app-build.yml, app-release.yml; pyproject.toml
app/vm/scenarios/mixer-common.sh, link-*.sh/.expect.json, dialog-connection*.sh/.expect.json,
    app/vm/packetcheck.py, app/vm/metrics.py
PROTOCOL.md, docs/findings/BLE.md, README.md, app/README.md, CLAUDE.md,
    specs/002-main-mixer-screen/research.md (C7 superseded note)
```

## Verification

1. Python gate and app gate after every task.
2. `tests/test_engine_latency.py` covers acceptance item 2 on the virtual clock.
3. VM: build on the host (`app/vm/build.sh engine`, `tauri`), `app/vm/run-all.sh` including the 007
   scenarios; screenshots reviewed; VM stopped afterwards.
4. CI dry run (`workflow_dispatch` of app-build on the branch): three OS green, self-test reports
   `api_version: 2`, `ble.available: true` and the backend name; record engine/exe sizes.
