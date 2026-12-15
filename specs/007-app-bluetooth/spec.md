# Feature 007: Bluetooth in the desktop app

Status: Merged (PR #22, master 7048938). App version 0.2.0, not yet released (no tag). Lessons: the owner's Android app disconnects often, so reconnect is treated as normal and measured (connection log + counters); a VM click-to-dump limit was raised 300 -> 450 ms with the cause unproven (watch for a real slowdown); Bluetooth on real hardware and the macOS/Windows backends beyond the CI import check stay unverified.

## Problem

The desktop app talks to the amp over USB only, and on Windows not at all (no Windows HID/USB
transport, F-005). The amp also has a Bluetooth LE control link that carries the identical
protocol, and the Python core already has a live-verified `BleTransport` (bleak). The owner asks:
"add Bluetooth compatibility to our desktop app. Be sure to be tolerant to Bluetooth delays. It
can be huge. When we have a big delay it should be shown somewhere in the interface."

Bluetooth is ~50x slower per transaction than USB (READ_BLOCK 0.29-0.55 s vs ~7 ms) and its
latency varies. Today's app would break on it: the initial read can exceed the fixed 5 s client
timeout, a fader drag piles up ~24 queued writes per second, the single-threaded engine blocks
every request behind a slow read, and the synchronous Tauri command freezes the window while it
waits (research R1). The owner's field-tested Android app adds real-amp evidence (research R12):
writes over BLE get no protocol reply (so today's Python `BleTransport` write path most likely
times out), slow acknowledgements of several seconds happen even at close range (it settled on
an 8 s timeout), back-to-back operations need an 80 ms gap, and it keeps the link warm with a
master read every 3 s instead of the USB keepalive. Owner decisions D1-D7, evidence and thresholds are in
[research.md](./research.md); the engine API delta is in
[contracts/engine-api.md](./contracts/engine-api.md), the UI in
[contracts/link-ui.md](./contracts/link-ui.md), the VM scenarios in
[contracts/vm-harness.md](./contracts/vm-harness.md).

## User stories

- **US1 Connect over Bluetooth (P1).** On Linux, macOS or Windows I open Option > Connection,
  choose Bluetooth, scan, see the amp with its signal strength, connect, and the mixer fills in
  channel by channel. Next start the app reconnects to the same amp by itself.
- **US2 Slow link stays usable (P1).** On a slow or jittery link every control still reacts at
  once; my changes are sent as fast as the link allows, the newest value wins, and I can see which
  changes are still pending. Nothing freezes.
- **US3 I can see the link quality (P1).** A small indicator shows the link level, the round-trip
  time and how many changes are pending, and escalates (colour and words) when the link gets slow,
  stalls or reconnects.
- **US4 Failures are honest (P2).** If a change cannot be applied I am told which one and the
  control shows what the amp really has. If the link drops, my last edits are applied after it
  comes back (within a minute), and I am told if they were discarded.

## Requirements

### Transport and engine

- **FR-001 BLE in the engine (D1, D6).** `device.connect {transport: "ble", address?}` opens the
  existing `BleTransport` (lazy bleak import, changed per FR-006); without `address` it uses the
  remembered device,
  else the name lookup (`AB OctaPro BLE`). The protocol is unchanged: only existing builders,
  session open as today, every constitution guard (no CMD 0x0a to CH0, no channel flag to CH0)
  stays in the builders and is covered by the existing write-guard tests over the new transport
  kinds too. USB, hid and fake behave as before.
- **FR-002 Discovery and memory (D1).** `ble.scan {seconds}` (1..30, default 6) returns devices
  `{address, name, rssi, is_octapro}` sorted by signal, OctaPro first; it runs off the request
  thread. `settings.get/set` read and write the per-user config only: `app.transport`
  (`usb`|`ble`), `ble.address`, `ble.name`. The address is never logged to the research log in
  full (last 2 octets only), never written to any repository file, and test fixtures use the
  documentation range `00:00:5E:00:53:xx`. Config path gains a Windows branch
  (`%APPDATA%\octapro\config.json`, old `~/.config` path read once if only it exists).
- **FR-003 Engine API version 2 (D6).** `api_version` becomes 2 (replies may come out of request
  order, `ble` accepted, new connection states, new error codes). `engine.hello.transports` lists
  `usb, hid, fake, ble, ble-sim`; `engine.hello.ble = {available, backend, error}` from a lazy
  import of bleak and its platform backend (no adapter access); `engine.hello.link_sim` = the
  active simulation profile or null. App and engine refuse a mismatch as today. New methods:
  `ble.scan`, `settings.get`, `settings.set`, `link.stats`, `link.log`, `requests.cancel`; new optional param
  `channel.read {priority: "normal"|"bulk"}`; new topic/event `link` / `event.link`; new error
  codes `BLE_UNAVAILABLE` -32010, `ADAPTER_OFF` -32011, `PERMISSION_DENIED` -32012, `CANCELLED`
  -32013 (DEVICE_NOT_FOUND and TIMEOUT reused). Details in contracts/engine-api.md.
- **FR-004 Device scheduler (D2).** Engine-local methods are answered at once on the request
  thread; device methods go into a priority queue served by one device worker: P0 writes and
  operations (FIFO), P1 single reads, P2 bulk reads (one job per channel), P3 keepalive. A write
  submitted before a read is always sent before it. `requests.cancel` removes queued jobs (reply
  `CANCELLED`); on link loss every queued job fails `NOT_CONNECTED` immediately. The scheduler is
  a pure step function with an injected clock (tests run without threads or sleeping).
- **FR-005 Latency measurement (D2).** Every transaction's round-trip is recorded: last, EWMA
  (alpha 0.3), p95 and max over the last 64 samples, separately for the op class (writes: reply or
  GATT acknowledgement; replies < 64 B) and the block class (READ_BLOCK); plus the age of the in-flight transaction, queue depth, current timeout,
  heartbeat interval, timeouts, stale frames, reconnects, MTU. A ring buffer keeps the last 300
  link log lines (packet hex, frame events, errors; BLE addresses shortened to the last 2 octets)
  for `link.log`. `link.stats` returns them; `event.link`
  sends them on every level change and at most once per second while connected (USB too).
- **FR-006 BLE transaction semantics and frame validation (D2, research R1/R2/R12).**
  - Requests are classified by `expected_reply(request)`: **reads** (READ_BLOCK, and the CMD 0x04
    queries at `0x00b0`: handshake, firmware, noise-gate get) wait for a reassembled `e0 a2`
    reply; **writes** (everything else, incl. session open) complete when the GATT
    write-with-response is acknowledged, and `transact()` returns the synthetic USB-layout ACK
    (`ee bb`) so callers keep their contract. This also fixes the CLI's BLE write path.
  - The notification reassembly moves into a pure `ble_frame.Reassembler` used by `BleTransport`
    and `ble-sim`. For a read it accepts only a frame with the expected length class and response
    address (`b0 <ch>` for READ_BLOCK); anything else (an `e0 a2` echo of a write, a late reply to
    an earlier request) is discarded as stale (counted, `warn_unknown`). It filters ACK frames,
    resyncs on the next `e0 a2` after junk, rejects a 240-byte channel block whose trailer
    checksum (research R1) fails and retries the read once, discards a partial buffer at timeout,
    and drains late frames for 300 ms after a timeout before the next operation.
  - Pacing: at least 80 ms between the end of one GATT operation and the start of the next.
  - MTU: `mtu` is reported; below 185 the connect proceeds with a research-log warning, the
    indicator tooltip names it and a reassembly timeout's detail mentions it. Requests larger than
    `mtu-3` are sent as is and logged (`ble_long_write`).
  - `close()` unsubscribes notifications so a reconnect never has two callbacks (duplicate chunks).
- **FR-007 Adaptive timeouts and loss (D2).** For `ble`, `ble-sim` and any simulated link the
  transaction timeout (read reply or GATT write acknowledgement) is `clamp(4 x p95 + 1 s, 8 s,
  20 s)` with the p95 of the request's class (20 s until 5 samples exist); the 8 s floor is the
  Android app's field-tested value. Connect timeout 10 s. Lost = bleak disconnect callback, or two
  failed transactions in a row and no valid reply for 30 s; a timeout alone is never a loss.
  USB/hid keep their fixed timeouts and the 3-keepalive-timeouts rule. A slow link is never
  reported lost while valid replies still arrive inside the ceiling.
- **FR-008 Heartbeat (D2).** USB/hid: the `a515` keepalive every `max(0.45 s, 2 x op EWMA)`
  (capped 10 s), knob events from its reply, as today. BLE/ble-sim: no `a515`; a master READ_BLOCK
  every `max(3 s, 3 x block EWMA)` (capped 15 s) whose volume yields the knob event (the input
  source is not refreshed by it; documented limit). Never more than one heartbeat queued or in
  flight; skipped while writes are queued or in flight and when another transaction completed
  within the interval.
- **FR-009 Link levels (D3).** Two RTT classes: op (writes, short replies) with `good` < 600 ms
  <= `slow` < 2000 ms <= `very_slow`, and block (READ_BLOCK) with 1200 / 4000 ms; the level is the
  worse of the two and the displayed round-trip is that class's EWMA. `stalled` when the in-flight
  transaction is older than max(5 s, 2 x its class EWMA). A class level rises immediately and falls
  after 3 consecutive samples below 0.8 x its lower threshold; `stalled` clears on the next valid
  reply. One pure function, table-tested.
- **FR-010 BLE errors (D6).** bleak/OS failures map to codes with a `detail`: no adapter or
  adapter off -> `ADAPTER_OFF`; OS permission denied (macOS TCC, BlueZ policy, Windows privacy) ->
  `PERMISSION_DENIED`; bleak or its backend missing/failed to import -> `BLE_UNAVAILABLE`; no
  device / connect failed -> `DEVICE_NOT_FOUND`; no reply within the ceiling -> `TIMEOUT`. bleak's
  typed exceptions are used where bleak has them, message matching otherwise; unit tests use
  fabricated exceptions. The UI shows the sentences in contracts/link-ui.md.

### Simulation (D4)

- **FR-011 Link simulator.** `octapro.transport.linksim`: `SimClock` (real and virtual),
  `LinkProfile` (string form `key=value,...`: `latency_ms, jitter_ms, drop, late, dup,
  drop_chunk, echo, gap_stall, slow_ack_ms, mtu, stall_at, stall_ms, disconnect_at, seed`),
  `LatencyTransport` (wraps any transport) and `BleSimTransport` (kind `ble-sim`: AmpState-backed
  peripheral producing BLE notifications through the real `Reassembler`; writes answered by a
  GATT acknowledgement and ACK frames only, as the real amp; faults incl. the Android field
  failure "read started < 80 ms after the previous operation stalls"; fixed scan results with
  documentation-range addresses). Enabled by `OCTAPRO_LINK_SIM` or the engine flag
  `--link-sim`; refused for real `usb`/`ble` (engine start fails with a clear message).
  Deterministic for a seed.

### Rust client and shell

- **FR-012 In-flight coalescing (D2).** Per key at most one write in flight; the newest value is
  held and sent when the reply arrives (and not sooner than 33 ms after the last send). Retry
  policy: `TIMEOUT`/`TRANSPORT_ERROR` -> retry the latest value up to 2 more times (a newer value
  replaces it); `OUT_OF_RANGE`/`INVALID_PARAMS`/`FORBIDDEN` -> failed at once; `NOT_CONNECTED` or
  link loss -> the value is kept as `waiting`. Pure logic with an explicit clock.
- **FR-013 Write state events.** The client emits `write-state {key, state, pending_count,
  error?}` with state `pending|applied|failed|waiting|dropped` to the UI. `pending_count` = keys
  pending or waiting.
- **FR-014 Replay policy (D2).** On link loss waiting values are kept up to 60 s from the loss;
  edits made meanwhile join them (latest wins). `write_resume()` (called by the UI after the
  post-reconnect reads) sends each once; expired ones become `dropped`. User disconnect, and an
  engine restart that needs a new user action, drop them at once. Operations are never replayed.
  This supersedes feature 002 research C7 ("never replayed").
- **FR-015 Client timeouts.** 5 s for engine-local methods; `seconds + 10 s` for `ble.scan`;
  60 s for `device.connect`; **no per-request timeout for other device methods** (a request can
  legitimately wait behind many writes on a 10 s link). Instead an engine-silence watchdog: no
  line at all from the engine (reply or event; `event.link` comes at least once per second while
  connected) for 30 s while any request is outstanding = engine hung -> the existing restart path.
- **FR-016 No blocking on the main thread.** `engine_call`, `write_flush` and every other Tauri
  command that may wait on the engine run off the main thread (async commands / blocking pool).
  The shell forwards `event.link` and `write-state` to the web UI, no longer drops held writes on
  loss (FR-014), reads the start-up transport from `settings.get` (`OCTAPRO_TRANSPORT` still
  overrides), and the `--engine-selftest` additionally requires `api_version == 2` and
  `hello.ble.available == true`.

### Web UI (D1, D3)

- **FR-017 Writes are keyed and optimistic.** Every absolute-value write uses a coalescing key
  (existing keys plus `mute:<ch>`, `phase:<ch>`, `spk:<ch>`, `pass:<ch>`, `master_mute`,
  `src_low`, `src_high`, `delay_unit`, `link`, `solo`, `route:<ch>:<input>`, `sens`, `gate_db`,
  `gate_on`); the display changes at once. Operations (preset save/recall, EQ reset, bridge,
  import/export, noise-gate measure) stay sequential and show their dialog busy state.
- **FR-018 Pending and failed display.** A control whose key has been pending for more than 300 ms
  gets the `pending` style (contracts/link-ui.md); `applied` removes it; `failed` shows the
  `failed` style for 2 s, re-reads the affected channel or master (rollback to the amp's truth) and
  sets the status text "Not applied: <what> (<reason>)".
- **FR-018a Verify by read-back over BLE (research R5, R12).** Over BLE "applied" only means the
  bridge acknowledged the write. When all keys of a channel (or master) are applied and nothing
  newer came for 1 s, the UI queues one `channel.read` (normal priority; `master.read` for master
  keys), coalesced per channel. A field differing from the display beyond its display resolution
  takes the amp's value, with the status text "Amp shows <what> <value>"; fields edited again
  meanwhile keep the displayed value. No verify read over USB/hid.
- **FR-019 Progressive initial read.** After connect: `master.read`, then `channel.read` 1..10 with
  `priority: "bulk"`, each channel shown as soon as it arrives; the status reads "Reading
  n/10". A channel that is selected while not loaded is read at once with normal priority. Edits
  to a not-yet-loaded channel are ignored (as while disconnected). Waiting values (FR-014) overlay
  the read values. The refresh after recall/import uses the same path. Reads still queued when the
  link is lost or the user disconnects are cancelled.
- **FR-020 Reconnect with backoff.** USB/hid: retry every 2 s (unchanged). BLE: 1, 2, 4, 8, then
  every 15 s; reset after a success. The UI shows `reconnecting` with the attempt number. No
  retries after a user disconnect. **Amended by FR-029:** after a lost link the first attempt is
  immediate (0 s), then 1, 2, 4, 8, 15 s (USB: 0 s, then 2 s).
- **FR-021 Link indicator (D3).** New element `link` in the empty top row (layout.json, x 210 y 2
  w 700 h 22). Over Bluetooth it is always visible while connecting, connected or reconnecting;
  over USB/hid it is hidden while `good` and appears at `slow` or worse. It shows a 0-3 bar glyph,
  the transport, the level words, the round-trip and the pending count, e.g. "Bluetooth: slow
  link 2.3 s, 4 changes pending", "Bluetooth: no reply for 12 s", "Bluetooth: reconnecting
  (attempt 3)". Level text, colours (contrast >= 4.5:1, tested) and formatting rules are in
  contracts/link-ui.md. If no `event.link` arrives for 5 s while connected, the UI shows `stalled`
  on its own (engine stuck). Under a simulated link the text ends with "(simulated)". Clicking the
  indicator opens the Connection dialog.
- **FR-022 Connection dialog (D1).** Option menu entry 7 "Connection..." opens `dlg_connection` in
  the existing dialog style: transport boxes USB / Bluetooth, Scan button, a list of up to 6 found
  devices (name, signal in dBm, "last used" marker), Connect, Disconnect, Forget, "Copy log"
  (copies `link.log` to the clipboard, for field reports from real hardware), and a message line
  for errors (FR-010 sentences). The choice and the device are saved with `settings.set` on
  a successful connect. The top `connect` button keeps its behaviour with the chosen transport.
  The `device` drop-down shows `BT` instead of `USB1` over Bluetooth.
- **FR-023 Layout.** `app/shared/layout.json` (version stays 3, additive): `link`,
  `opt_item_7` (opt_menu grows by 22 px), `dlg_connection` with its children (incl.
  `conn_copy_log`), colours
  `link_good`, `link_slow`, `link_very_slow`, `link_alert_bg`, `link_alert_text`,
  `pending_outline`, `failed_outline`, and `deliberate_differences` entries for `link`,
  `opt_item_7` and `dlg_connection` (our own additions; the original is USB-only). The layout dump
  includes the indicator's text and level for the VM checks.

### Platform and build (D5)

- **FR-024 Frozen engine with bleak.** The PyInstaller spec no longer excludes bleak; it includes
  `octapro.transport.ble`, `ble_frame`, `linksim` and the platform's bleak backend submodules
  (`collect_submodules`), plus `winrt` modules and DLLs on Windows. The freeze step installs the
  `ble` extra (pinned `bleak>=3.1,<4`). The build-only CI matrix stays green and its self-test
  proves `hello.ble.available` on Linux, macOS and Windows; the Windows portable exe stays one
  file without a console window.
- **FR-025 macOS permission text.** `app/tauri/src-tauri/Info.plist` with
  `NSBluetoothAlwaysUsageDescription` ("OctaPro uses Bluetooth to connect to your amplifier."),
  merged by Tauri into the bundle; no entitlements. A test checks the file and key.

### Tests and docs

- **FR-026 Tests.** Offline, Linux, no hardware: pytest for the reassembler and its failure modes
  (MTU 23/185/247, ACK interleave, stale, duplicate, junk, partial, ack-only, long write), the
  length-field rule over every builder, the trailer checksum over the fixture and replay table,
  link health (levels, hysteresis, timeouts, keepalive interval, loss), scheduler (priorities,
  cancel, no pile-up), the engine at simulated 0.4 s / 3 s / 10 s with jitter and drops (virtual
  clock), BLE connect/scan/errors with a stub bleak, config; Rust tests for the coalescer and
  client timeouts; vitest for the level formatter, store pending/rollback/overlay, writer keys,
  connection backoff/progressive read, the indicator and the dialog; VM scenarios
  (contracts/vm-harness.md) with screenshots.
- **FR-027 Docs.** PROTOCOL.md (length-field observation, channel-block trailer checksum, BLE
  write semantics: ACK frames only, completion on the GATT acknowledgement), docs/findings/BLE.md
  (stale write-verification sentences corrected, "Desktop app" section), app/README.md (Bluetooth:
  per-OS notes, permission prompts, what is unverified, Windows users can connect over Bluetooth),
  README "Transports", CLAUDE.md layout lines; specs/002 research C7 marked superseded.
- **FR-028 Version 0.2.0.** App version files bumped to 0.2.0 (research R10); no tag here.
- **FR-029 Reconnect resilience (owner input 2026-12-15).** The owner's Android app works but
  disconnects and reconnects a lot; the desktop app must be better, and measurably so (only the
  already recorded numbers of that app are context; its design is not copied). (1) After a lost
  link the FIRST reconnect attempt is immediate (0 s), then the backoff of FR-020. (2) After every
  reconnect: the session-open packet is sent again (it is part of `device.connect`), all ten
  channels and the master are re-read progressively, waiting edits are replayed per the 60 s rule
  (FR-014), and no value that was read before the drop is shown as current: from the loss until
  its re-read every channel is marked unloaded (dimmed, `--`). (3) The engine keeps a connection
  event log (extends the 300-line link log): each disconnect with its cause (`os_disconnect` =
  the OS/bleak disconnect signal or `LinkLost`, `failure_count` = USB 3-timeouts rule,
  `silence_watchdog` = BLE rule of 2 failures and 30 s without a valid reply, `user`), the link
  uptime before it, the last measured round-trip, and the time to reconnect. Counters
  (`disconnects`, `reconnects`, `avg_reconnect_s`, `longest_outage_s`; user disconnects are
  logged but not counted) are part of `link.stats` (`conn` object, api 2 additive), shown in the
  Connection dialog next to "Copy log" and included in the copied text. (4) The link simulator
  gets a repeated-drop mode (`disconnect_every=MIN..MAX` seconds, seeded, deterministic) and an
  acceptance test on the virtual clock proves: the store stays usable (no exception, edits to
  loaded channels accepted after each re-read), no edit is lost (waiting edits are replayed after
  each drop), counters are correct, no duplicate notification callbacks after many reconnects. The
  engine-silence watchdog of the client (engine process stuck) restarts the engine, which resets
  the counters; that case is not counted.

## Non-goals and known limits

- Firmware update over BLE, the Windows HID/USB transport (F-005), signing/notarisation, a pairing
  UI (the OS handles pairing if ever needed), BLE MTU negotiation, the CMD 0x90 car presets and the
  `01 fe` media namespace.
- Several amps over Bluetooth at once; USB and Bluetooth at the same time.
- Cancelling a running preset import (it shows progress; over BLE it can take about a minute).
- No hardware verification in this feature; everything is proven on the emulator and the
  simulator. See research R11 for the list of unverified points.

## Risks

| Risk | Mitigation |
|---|---|
| R-1 bleak backend not collected by PyInstaller on some OS (runtime import) | explicit hidden imports per platform; CI self-test requires `hello.ble.available` on all three OS |
| R-2 macOS kills the engine on first CoreBluetooth use, or TCC attributes it to the engine not the app | Info.plist key in the app bundle; engine is a child of the app; documented manual check; failure maps to `PERMISSION_DENIED` |
| R-3 Write semantics over BLE differ per command (Android evidence: ACK frames only, no reply) | writes complete on the GATT acknowledgement, a stray echo is tolerated (ble-sim `echo`); verify read-back (FR-018a); listed as unverified for the commands the Android app never sends |
| R-3b 80 ms pacing or 8 s floor not right for bleak/desktop stacks (tuned on Android) | constants in one place, measured in `link.stats`; "Copy log" gives the owner a field report path |
| R-4 Trailer checksum hypothesis wrong for some real blocks | re-checked on the full replay table (T001); downgrade to a warning if any block fails |
| R-5 Device drops a BLE session without `a515` or with a 3 s+ heartbeat | the Android app runs long sessions with exactly this (3 s master read, no `a515`); heartbeat skipped only when other traffic completed within the interval |
| R-6 Scheduler/threading change regresses USB behaviour | golden transcripts and all existing engine tests stay green; VM mixer scenarios re-run on USB(hid) |
| R-7 Replay applies an edit the user no longer wants after a long outage | 60 s window; user disconnect drops; "N changes discarded" message |
| R-8 Larger engine and exe (pyobjc/winrt) | size recorded in the dry run; acceptable for an alpha |
| R-9 VM guest has no Bluetooth stack | VM uses `ble-sim` + link simulation; the real-ble error path is a scenario of its own |

## Acceptance

1. Gates clean: ruff, mypy, pytest; app gate (`app/vm/check.sh`: cargo fmt/clippy/test, npm
   typecheck/test).
2. Engine tests (virtual clock) at 0.4 s, 3 s and 10 s latency with +-30 % jitter and 5 % drops:
   the initial progressive read completes with >= 80 ms between BLE operations, levels are good /
   very_slow / stalled-then-very_slow as in research R3, a 2 s fader drag sends at most
   `ceil(2 s / RTT) + 2` gain writes and the last one carries the final value, over ble-sim every
   write completes on the acknowledgement (no 8 s wait for a reply that never comes) and is
   followed by one verify read, no `disconnected` event at 10 s, `disconnected` after a
   `disconnect_at` fault within 30 s + one keepalive interval, stale frames are counted and never
   decoded as data.
3. VM scenarios (contracts/vm-harness.md) pass with screenshots: indicator texts and colours at the
   three latencies, pending count rising and falling during a drag, packetcheck coalescing bound,
   a dropped link reconnecting and replaying an edit, the Connection dialog with the simulated
   scan list, the real-`ble` error message in the VM; existing mixer and dialog scenarios still
   pass over hid.
4. UI never blocks: in the 10 s scenario the layout dump shows a dragged fader's new value within
   one frame of the input (metrics line), and the window keeps repainting (screenshots differ while
   waiting).
5. CI build-only matrix green on Linux, macOS and Windows with the self-test reporting
   `api_version 2` and `ble.available true`.
6. Public-repo review: no real BLE address, no owner data, nothing from the private Android app.
