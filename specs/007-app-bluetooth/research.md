# Research: Bluetooth in the desktop app (feature 007)

Date: 2026-12-15. Inputs: `docs/findings/BLE.md`, `PROTOCOL.md`, the shipped `BleTransport`
(`src/octapro/transport/ble.py`, `ble_frame.py`), the engine (`src/octapro/engine/*`), the Rust
client (`app/crates/engine-client`), the Tauri shell and web UI (`app/tauri/`), the PyInstaller
spec, the app workflows and the fake device fixture. Everything below is from this public repo.

**The owner's Android app.** The owner has a private Android app for this amp. It was made
available read-only during this spec work (a local checkout on the owner's machine) and its
field-tested BLE behaviour is summarised, in our own words, in **R12**; every number taken from it
is cited as "owner's Android app, field-tested". Only conclusions (numbers, behaviours) are
recorded; **no code, comments, identifiers, keys, device addresses or other content from it may
be copied into this public repository** (constitution I). The owner may point to it again later
for a comparison under the same rule.

## Owner decisions (copied, final 2026-12-15, full-auto)

- **D1** The app connects over USB (today) OR Bluetooth LE via the existing Python BleTransport
  (bleak) inside the engine. UI addition: a transport choice + device discovery (scan list with
  name/signal, connect/disconnect, remember last device by address stored only in the per-user
  config, never committed). The original vendor Windows app is USB-only, so this is our own
  addition: keep the original look; put it in a minimal, consistent place (status bar / Option
  menu entry + small dialog in the existing dialog style; update app/shared/layout.json and the
  layout tests).
- **D2** DELAY TOLERANCE is the core requirement. Measure round-trip latency of every
  transaction (last, smoothed, p95/max over a window); adaptive per-request timeouts derived from
  it (never fixed short ones; generous ceiling); the UI must never block on the amp: writes remain
  coalesced per key (latest wins) and queued, reads cancellable/prioritised, no request pile-up
  when latency >> poll interval; keepalive interval scaled to the measured latency; disconnect
  detection counts consecutive failures scaled to latency (a slow link is not a lost link; lost =
  no valid reply within a long ceiling); initial read of 10 channels (~5 s on BLE) shown
  progressively; optimistic UI with an explicit "pending / applied" state for writes and a defined
  behaviour for write failure (rollback or retry, specify); reconnect with backoff without losing
  the user's pending edits policy (specify). Fragmentation/MTU, notification reassembly timeouts,
  out-of-order or duplicate notifications, and stale replies must be covered as failure modes with
  tests.
- **D3** LATENCY INDICATOR: always visible when connected over Bluetooth (optionally USB), showing
  level (good / slow / very slow / stalled), the measured round-trip in ms and the count of pending
  writes; escalates visibly (colour + text, e.g. "Bluetooth: slow link 2.3 s, 4 changes pending"),
  shows "stalled / reconnecting". Define thresholds (rationale from BLE.md numbers), layout.json
  placement, colour accessibility, tests (unit tests of the level function + VM screenshots).
- **D4** TESTING WITHOUT BLE HARDWARE: a deterministic latency/jitter/drop injecting transport
  wrapper on top of the fake/AmpState transport, configurable via env/CLI for the engine (e.g.
  `OCTAPRO_TRANSPORT=fake` + a latency variable); a `ble-sim` mode mimicking BleTransport
  framing/notification reassembly if cheap; engine tests (fake clock, no sleeping), vitest and VM
  scenarios at 0.4 s, 3 s, 10 s latency with jitter and dropped replies proving no UI freeze,
  correct indicator levels, pending counts, coalescing, recovery. State what stays unverified on
  real hardware (bleak on each OS, pairing, real MTU).
- **D5** PLATFORM PLUMBING: bleak inside the PyInstaller engine on Linux (BlueZ/DBus), macOS
  (CoreBluetooth; Info.plist NSBluetoothAlwaysUsageDescription via Tauri bundle config,
  entitlements; unsigned app and TCC prompt behaviour), Windows (WinRT; the portable exe embeds
  the engine from feature 006; hidden imports/collect for bleak backends; no console window). CI
  build-only matrix keeps passing; the engine self-test also covers importing the BLE backend
  lazily without hardware. Windows also gets BLE this way (the "no Windows HID transport" limit
  does not block BLE users).
- **D6** Safety: protocol identical over BLE (no new packet layouts in the app); only existing
  builders; never CMD 0x0a to CH0 etc.; engine API additions versioned and documented (contracts
  under specs/); engine methods for scan/connect with a transport param; error codes for
  BLE-specific failures (adapter off, permission denied, device not found, timeout) with
  user-readable UI messages.
- **D7** Not in scope: firmware update over BLE, Windows HID/USB transport, signing, pairing UI
  beyond what the OS does.

## R1 Measured BLE timing and what it means for the app

From `docs/findings/BLE.md` "Timing" (macOS, shipped `BleTransport`, 28 transactions):

| Transaction | Response | Round-trip |
|---|---|---|
| handshake / firmware query (CMD 0x04) | short (43-102 B) | 135-175 ms |
| READ_BLOCK per channel | 240 B block | 290-550 ms, p50 ~355 ms |
| USB, any | - | p50 ~7 ms, worst ~0.4 s |

Derived numbers for the app (computed, not measured):

- **Initial read** = master block (~137 B, est. 0.2-0.3 s) + 10 x READ_BLOCK = **~3.8 s at p50,
  ~5.8 s at worst** (10 x 0.55 + 0.3), plus the 80 ms pacing gap between GATT operations (R12:
  11 x 80 ms = 0.9 s) and the 300 ms settle after session open -> **~5-7 s**. The owner's "~5 s"
  estimate matches the healthy case.
- **Fader drag.** The UI submits a value per pointer move; the Rust coalescer
  (`coalesce.rs`) lets one value per key through every 33 ms and fires it without waiting for the
  reply (`write_coalesced` -> `fire`). A write over BLE costs one write-with-response (ATT write
  response; ~one to two connection intervals, est. 50-150 ms) plus the 80 ms pacing gap (R12),
  so the link drains at most ~5-7 writes/s while a drag offers ~30/s: **the engine's stdin queue grows by ~24 requests per second of dragging**; 2 s of
  dragging leaves ~50 queued writes = ~8 s of backlog during which every other request (a mute
  click, a read) waits. At an injected 3 s latency the backlog of the same drag is ~3 minutes.
  This is the pile-up D2 forbids; the fix is in-flight-based coalescing (R5).
- **Engine is single-threaded.** `rpc.serve` handles one request at a time on the stdin thread
  (`rpc.py` `serve`). A `channel.read_all` over BLE holds it for 4-6 s; nothing else (not even
  `device.status`) is answered meanwhile.
- **Fixed 5 s client timeout.** `ClientConfig::request_timeout = 5 s` (`lib.rs`) applies to every
  call, including `channel.read_all`. At worst-case BLE timing the initial read **already exceeds
  5 s and fails** before any extra latency, and the UI then reports a timeout and reconnects in a
  loop. Device calls need a different timeout model (R4).
- **Main-thread blocking.** `engine_call` in `app/tauri/src-tauri/src/main.rs` is a synchronous
  `#[tauri::command]`; Tauri 2 runs non-async commands on the main (event loop) thread, so every
  slow device call freezes the window for its duration. It must become async / run off the main
  thread (FR-016).
- **Keepalive.** `BLE_KEEPALIVE_INTERVAL_S = 1.0` with the USB `a515` keepalive packet. Whether
  the amp answers `a515` over BLE was never recorded (the BLE timing table has only handshake,
  firmware and READ_BLOCK), and the owner's field-tested Android app sends **no** `a515` over BLE
  at all: it reads the master block every 3 s instead, which also syncs the knob volume, and it
  pauses that poll while a control is busy (R12). At 3 s latency a fixed 1 s interval would also
  queue a new keepalive before the previous one returned (pile-up). The BLE.md claim that the
  device drops a quiet session after ~1 s was never measured; the Android app runs for long
  sessions with a 3 s master-read heartbeat, which bounds the real idle limit from below.
- **Write completion over BLE (corrected by R12).** `BleTransport.transact` waits for an `e0 a2`
  data frame and filters ACK frames (`ee bb`, `ee 55`, ...). The owner's Android app, field-tested
  on the real amp, found that **write-style commands get only short ACK frames over BLE, never an
  `e0 a2` response**; it completes a write when the GATT write-with-response is acknowledged and
  confirms the value by re-reading the channel block. So the shipped Python `BleTransport` most
  likely waits its full 5 s and raises `TransportTimeout` on every write (the device has applied
  the write by then). BLE.md's live sessions confirm writes by a read-back block diff
  (`ble_mute_test.py` uses its own script, not `BleTransport.transact`), and its master-volume hex
  `e0 a2 08 00 b7 00 0c ...` is byte-identical to the written packet, i.e. most likely the sent
  packet, not a reply. Consequence (FR-006): over BLE a write completes on the GATT write
  acknowledgement; an `e0 a2` frame that happens to arrive is tolerated and discarded; the BLE.md
  sentence implying `octaproctl --transport ble write ...` was verified is corrected (T010).

### Observation: bytes [2:4] are a length field

For every builder, `u16_LE(pkt[2:4]) + 4` equals the length of the meaningful packet (checksum
included): session open / READ_BLOCK / channel flags `05 00` -> 9 bytes (checksum [8]); CMD 0x08
-> 12 (checksum [11]); CMD 0x0a -> 14 ([13]); CMD 0x1c -> 32 ([31]); CMD 0x20 -> 36 ([35]);
CMD 0x2c -> 48 ([47]); CMD 0x04 -> 8 (no checksum; byte [8] is the stale leftover PROTOCOL.md
describes); CMD 0x90 -> 148 (BLE.md "~147 bytes"). The BLE response length rule
(`u16_LE(frame[2:4]) + 4`, from the vendor mini-program) is the same rule. So the "CMD byte" is
really the low byte of a length. The app does not depend on this; the BLE validator (FR-006) uses
it to classify a stray frame (a frame shaped like one of our requests is never accepted as a read
reply). To be recorded in PROTOCOL.md as an observation backed by the builder table (T010), with
a test over every builder.

### Observation: channel-block trailer is a checksum

On all ten channel blocks of the fixture (`src/octapro/transport/fake_device.json`, generated from
the real captures), in the USB response layout (`status[0:2] magic[2:4] dlen[4:6] addr[6:8]
block[8:]`):

    block[239] == (sum(resp[4 : 8 + 239]) - 0x12) & 0xFF        # dlen + addr + block[0:239]

checked CH1..CH10, 10/10 match (computed in this session). The master block (dlen 0x89) does not
follow it (its tail is different data). BLE.md already noted that byte 239 "tracks" the mute flag.
This gives an integrity check for 240-byte channel blocks over BLE (catches a duplicated or
missing notification chunk, which the length rule alone cannot). Before relying on it, T001
re-checks it on every READ_BLOCK response in `usb1.pcapng`/`usb2.pcapng` (via
`docs/replay_table.json`); if any real block fails, the check is downgraded to a research-log
warning only. `AmpState` must then recompute the trailer after writes so the fake/shim stays
consistent with the real device (T002).

## R2 Failure modes on the BLE link (D2) and their handling

| Failure mode | Real or modelled | Handling (FR) | Test |
|---|---|---|---|
| Response chunked into many notifications (MTU 185 -> 182 B payload; 23 -> 20 B) | real (BLE.md: ~a dozen chunks per block) | reassembly by length rule, any chunk size | ble-sim MTU 23/185/247 |
| ACK/status frames interleaved (`ee bb`, `ee 55`, `be 70 ...`) | real (applet discards them; Android app: writes get only these) | filtered; a write completes on the GATT write acknowledgement, never waits for a frame (FR-006) | ble-sim default write mode |
| Back-to-back GATT operations stall a response mid-reassembly | real (Android field log: reads fired 2-3 ms apart, then a master read stalled until timeout) | 80 ms minimum gap between the end of one GATT operation and the start of the next (FR-006) | unit test with virtual clock; ble-sim `stall_if_gap_below` fault |
| MTU below 185 | real on Android without negotiation (default 23); firmware never seen working below 185 (Android app) | report `mtu`; below 185: connect still proceeds, a warning goes to the research log and the indicator tooltip, and a reassembly failure names the MTU | stub mtu 23 |
| Stale reply: the late answer to a timed-out request arrives during the next transaction | real risk whenever a timeout fires | per-request validation (length/addr), mismatches discarded and counted; buffer drained after a timeout | ble-sim `late` fault |
| Duplicate notification (OS delivers a chunk twice, e.g. two notify subscriptions after a reconnect) | plausible (BlueZ double `start_notify`) | close unsubscribes; channel-block trailer check rejects a corrupted block; one retry | ble-sim `dup` fault |
| Out-of-order notifications | GATT notifications on one connection are ordered (ATT over one L2CAP channel), so within a transaction this cannot happen; across transactions it is the stale-reply case | as stale reply | ble-sim `late` |
| Junk / partial frame at buffer start | possible after a drop | resync: scan forward to the next `e0 a2` | unit test |
| Reassembly never completes (chunk lost) | real | the transaction timeout fires; partial buffer discarded | ble-sim `drop_chunk` |
| Request larger than MTU-3 | not with the app's commands (largest used: 48 B gain vector; the 147 B car preset is not used and is below 182) | sent as is (OS long write); logged with `warn_unknown("ble_long_write")` | unit test with stub mtu 23 |
| Link stalls for seconds and recovers | real in RF noise | slow != lost: adaptive timeouts, stalled indicator, no disconnect before the ceiling | linksim `stall` |
| Link really lost (amp off, out of range) | real | bleak disconnect callback = immediate; else no valid reply for 30 s | linksim `disconnect_at` |

## R3 Indicator levels and thresholds (D3)

Round-trips are kept in two classes, because on a healthy BLE link a block read is naturally
2-3x a short operation (size-dependent, BLE.md "Latency scales with response size"):
**op** = writes (GATT write acknowledgement over BLE, reply over USB) and short replies
(< 64 B: handshake, firmware, keepalive on USB); **block** = READ_BLOCK replies. Each class has
its own thresholds (block = 2x op); the level is the worse of the two, and the indicator shows the
EWMA of the class that decided it. Both classes keep getting samples while idle: the BLE heartbeat
is a master READ_BLOCK (R4), writes feed the op class.

| Level | Rule | Rationale |
|---|---|---|
| `good` | op EWMA < 600 ms and block EWMA < 1200 ms | healthy BLE short RTT 135-175 ms, block 290-550 ms; ~3.5x / ~2x headroom for a busy 2.4 GHz band and the occasional slow acknowledgement the Android app saw even at close range; USB (7 ms) is always good |
| `slow` | op 600..2000 ms or block 1200..4000 ms | a fader drag still converges within ~2 s; the user notices lag |
| `very_slow` | op >= 2000 ms or block >= 4000 ms | a single click takes > 2 s to be confirmed; the user should know |
| `stalled` | an outstanding transaction older than max(5 s, 2 x its class EWMA) | nothing confirmed for a long time; shown before the 8 s transaction timeout fires, link not yet declared lost |
| `reconnecting` | (UI) link lost, retries running | - |

EWMA alpha 0.3; window of the last 64 samples for p95 and max. **Hysteresis:** the level rises as
soon as the EWMA crosses a threshold; it falls only after 3 consecutive samples below 0.8 x the
lower threshold of its class. `stalled` clears on the next valid reply. The Android app's
experience (slow acknowledgements now and then, even at close range) is why one spike must not
flip the level back and forth: a single 5 s spike on a 150 ms link lifts the op EWMA to ~1.6 s
(slow) and it decays back to good after a few normal samples. With the owner's test latencies:
0.4 s -> good; 3 s -> very slow (op); 10 s -> stalled during the first wait (5 s rule), then very
slow once the EWMA has learned ~10 s (stall threshold then 20 s).

**Accessibility.** Text always names the level (colour is never the only signal), plus a 0-3 bar
glyph. Colours on the window background `#003467` (layout.json `colors.window_bg`), WCAG contrast
computed from relative luminance: good `#c8d0d8` (8.0:1), slow `#ffd23f` (8.6:1), very slow
`#ff9a3c` text (5.9:1), stalled/reconnecting: white text on a `#b3261e` pill (6.5:1; the pill
itself is only 1.9:1 against the background, so the text, not the pill, carries the state). A test
computes all four ratios from layout.json and requires >= 4.5:1 (T014). No blinking.

## R4 Timeouts, keepalive and loss (D2)

- **Per-transaction timeout (BLE, ble-sim, and any transport under link simulation):**
  `T = clamp(4 x p95 + 1 s, 8 s, 20 s)` (p95 of the request's class); until 5 samples exist
  `T = 20 s`. The 8 s floor is the owner's Android app's field-tested response timeout, raised
  there from 3 s because the real amp occasionally acknowledges a write or answers a channel read
  slowly even at close range and 3 s misreported those as a lost link; today's 5 s Python value
  is below it. At 3 s latency T = 13-17 s (with jitter); at 10 s latency T = 20 s (ceiling). The same timeout
  bounds the GATT write acknowledgement. Connect timeout stays 10 s (Python and Android agree).
  USB and hid keep their existing fixed timeouts.
- **Pacing:** at least 80 ms between the end of one GATT operation and the start of the next
  (owner's Android app, field-tested: back-to-back reads 2-3 ms apart were followed by a master
  read stalling mid-reassembly). Applies to `ble` and is modelled by `ble-sim`.
- **Lost:** BLE: the bleak disconnected callback (immediate), or at least two failed
  transactions in a row and no valid reply for **30 s**. A timeout alone is not a loss (the
  Android app treats any timeout as a lost link and shows an error screen; on a desktop with a
  laptop in the car we prefer to keep going and show `stalled`). USB/hid: unchanged, three
  keepalive timeouts in a row (`poller.MAX_TIMEOUTS`).
- **Heartbeat:** USB/hid keep the `a515` keepalive at `max(0.45 s, 2 x op EWMA)`. **BLE sends no
  `a515`** (never shown to be answered over BLE; the Android app does without it): the heartbeat
  is a master READ_BLOCK every `max(3 s, 3 x block EWMA)` capped at 15 s (3 s = Android app), which
  also yields the knob volume event. Over BLE the input-source indicator therefore follows the
  user's selection and the post-connect read, not the knob (documented limit). A heartbeat is
  never queued while one is queued or in flight, and is skipped while writes are queued or in
  flight and when any other transaction completed within the interval (the Android app pauses
  its poll while a control is busy).
- **Client (Rust) timeouts:** the engine now answers every device request itself (a reply or a
  `TIMEOUT` error within its own ceiling). The client keeps 5 s for engine-local methods
  (`engine.*`, `device.status`, `link.stats`, `settings.*`, `requests.cancel`), uses `seconds` +
  10 s for `ble.scan` and 60 s for `device.connect`, and has **no per-request timeout** for other
  device methods: a read queued behind a dozen keyed writes on a 10 s link may wait minutes and is
  still correct. A hung engine is detected by silence instead: no line from the engine for 30 s
  while a request is outstanding (`event.link` arrives at least once per second while connected).

## R5 Writes: coalescing, pending state, failure, replay (D2)

- **In-flight coalescing.** Per key at most one write in flight; while it is in flight the newest
  value is held (latest wins) and sent when the reply arrives (still at most one per 33 ms). On
  USB this behaves like today (replies in ~7 ms); on BLE the send rate adapts to the link, so the
  queue depth per key is <= 1 and there is no pile-up (R1). Per-key order is preserved; order
  across keys is not guaranteed (independent registers converge). Multi-packet operations (preset
  save/recall, EQ reset, bridge, import/export, noise-gate measure) stay sequential, as today.
- **All absolute-value writes become keyed**, including toggles (mute, phase, EQ pass, speaker
  type, sources, link, routing cell, sensitivity, gate). They set an explicit value, so latest-wins
  and replay are idempotent; this removes the `Writer` chain wait that would otherwise stall
  later clicks behind a slow toggle.
- **Pending/applied.** The client reports per key `pending` (sent or held), `applied` (the engine
  replied ok for the latest value), `failed`, `waiting` (held during a disconnect), `dropped`.
  Pending count = keys pending or waiting. Over BLE "applied" means the bridge acknowledged the
  GATT write (there is no protocol reply).
- **Verify by read-back over BLE.** The owner's Android app trusts only a read-back: after a
  write it re-reads the channel block and lets that clear the busy state, and only if no newer
  value arrived meanwhile (otherwise a late read snaps the control back mid-gesture). We adopt
  this for BLE in a cheaper form: when a channel's keys have all been applied and nothing newer
  came for 1 s, the UI queues one `channel.read` (normal priority) for that channel (master for
  master keys), coalesced per channel; a value that differs from the displayed one beyond its
  display resolution is replaced by the amp's value with the status text "Amp shows <what>
  <value>". Keys edited again before the read returns keep their displayed value (overlay).
  Over USB the write reply already comes from the amp, so no verify read.
- **Failure policy (decided): retry, then roll back to the amp's truth.** Retryable errors
  (`TIMEOUT`, `TRANSPORT_ERROR`) retry the latest value up to 2 more times (a newer value replaces
  the retry). Non-retryable (`OUT_OF_RANGE`, `INVALID_PARAMS`, `FORBIDDEN`) fail at once. On
  `failed` the UI re-reads the affected channel (or master) and shows what the amp really has,
  with the status text "Not applied: <what> (<reason>)". Re-reading instead of restoring a cached
  "previous value" is the only way to be right when the write may have landed but its
  acknowledgement was lost.
- **Disconnect policy (decided): keep and replay for 60 s.** When the link is lost, the newest
  value of each pending key is kept (`waiting`) and new edits keep going into the same set. After
  a reconnect the app first reads master and all channels, applies them under an overlay of the
  waiting values, then replays each waiting key once. Waiting values older than 60 s are dropped
  (the UI then shows the amp's values and "N changes discarded"). A user disconnect drops them at
  once. Operations (above) are never replayed. This supersedes the "never replayed" rule of
  feature 002 (research C7).

## R6 Engine concurrency (D2)

A device scheduler replaces the single-threaded request loop for device methods: the stdin thread
parses requests and answers engine-local methods at once; device methods go into a priority queue
served by one device worker (the amp is half-duplex; one transaction at a time). Priorities:
P0 writes and operations (FIFO), P1 single reads requested by the UI, P2 bulk reads (initial read,
refresh), P3 heartbeat (USB keepalive / BLE master read). Replies may arrive out of request order (JSON-RPC pairs by id; the Rust
client already does). `requests.cancel` removes queued requests (reply `CANCELLED`); on loss
every queued request fails with `NOT_CONNECTED` at once. `channel.read_all` stays for
compatibility (P2, one job per channel so writes interleave). The scheduler is written as a pure
step function with an injected clock so engine tests drive it without threads or sleeping.

## R7 Simulation without hardware (D4)

- `LinkProfile` (string form, e.g. `latency_ms=3000,jitter_ms=500,drop=0.05,seed=7`) parsed from
  `OCTAPRO_LINK_SIM` or the engine flag `--link-sim`; fields: `latency_ms`, `jitter_ms` (uniform
  +-), `drop` (probability a reply is lost), `late` (a lost reply arrives during the next
  transaction), `dup` (a chunk is delivered twice; ble-sim), `drop_chunk`, `echo` (writes are
  additionally answered by an `e0 a2` echo frame, to prove it is tolerated; ble-sim), `gap_stall`
  (a read that starts less than 80 ms after the previous operation stalls mid-reassembly, the
  Android field failure; ble-sim), `slow_ack_ms` (GATT write acknowledgement delay; ble-sim),
  `mtu` (ble-sim, default 185), `stall_at`/`stall_ms`, `disconnect_at`, `seed`. Deterministic for a seed.
- `LatencyTransport(inner, profile, clock)` wraps any transport (fake, hid shim, ble-sim). It is
  accepted only for the `fake`, `hid` and `ble-sim` kinds, never for real `usb` or `ble`, and
  `engine.hello` reports the active profile so the indicator can show "(simulated)" in screenshots.
- `ble-sim` transport kind: an AmpState-backed peripheral that strips the status word, splits
  responses into `mtu-3` chunks, answers writes with a GATT acknowledgement plus `ee bb` ACK
  frames only (as the real amp does per the Android app), injects ACK frames and feeds the
  notifications
  through the same pure reassembler `BleTransport` uses. Cheap because the reassembler is refactored
  out of `BleTransport._on_notify` into `ble_frame.Reassembler` (sans-io) anyway.
- Clock: `SimClock` protocol (`now()`, `sleep()`), a real one and a virtual one where `sleep`
  advances time instantly; the scheduler, link health and LatencyTransport take it as a parameter.
- In the VM the wrapper sits on the `hid` transport (the uhid shim), so `packetcheck` still sees
  every packet and can prove coalescing (few packets for a long drag, final value correct).
- Scan results under `ble-sim` are fixed fake devices with addresses from the IEEE documentation
  range `00:00:5E:00:53:xx` (RFC 7042), so screenshots and fixtures never show a real address.

## R8 Platform plumbing (D5)

Dependency resolution checked in this session with `uv pip compile --python-version 3.15
--only-binary :all:` for `bleak>=0.22`: **bleak 3.1.0 resolves to wheels on all three targets**:
Windows x64 -> `winrt-runtime` 4.2.1 + `winrt-windows-devices-bluetooth*`,
`-devices-enumeration`, `-devices-radios`, `-foundation(-collections)`, `-storage-streams`;
macOS arm64 -> `pyobjc-core` / `-framework-corebluetooth` / `-cocoa` / `-libdispatch` 13.1;
Linux x64 -> `dbus-fast` 5.2.0. The pyproject `ble` extra is pinned to `bleak>=3.1,<4` (the CLI
code uses `return_adv=True` / `adv.rssi`, which is the current API).

**PyInstaller.** `app/engine/octapro-engine.spec` currently **excludes** `bleak`, and the freeze
step runs `uv sync --group freeze` without the `ble` extra. The contrib hook
(`_pyinstaller_hooks_contrib/stdhooks/hook-bleak.py`, 2026.11) only collects the long-gone
`backends\dotnet` data on Windows, so it does not help with the current winrt backend. bleak picks
its backend at runtime by importing `bleak.backends.<platform>` inside functions; the spec must
therefore list `octapro.transport.ble`, `octapro.transport.ble_frame`, `octapro.transport.linksim`
and `collect_submodules("bleak.backends.<this platform>")` (bluezdbus / corebluetooth / winrt) as
hidden imports, and on Windows `collect_submodules("winrt")` + `collect_dynamic_libs("winrt")`;
on macOS the pyobjc frameworks come with their own hooks. Proof: `engine.hello` gains
`ble: {available, backend, error}` computed by importing bleak and its platform backend module
lazily (no adapter access, no scan, no TCC prompt: bleak creates the CoreBluetooth manager only
when a scanner/client is constructed), and the CI self-test (`--engine-selftest`) requires
`available=true` on all three runners.

**Linux.** bleak talks to BlueZ (>= 5.55 per bleak docs) over the system D-Bus with `dbus-fast`;
no extra permission for the active desktop user under the default BlueZ policy. AppImage/deb/rpm
need nothing extra. The VM guest likely has no adapter or BlueZ: then `ble.scan` fails with
`ADAPTER_OFF` (or `BLE_UNAVAILABLE`), which is itself a scenario screenshot (the error message).

**macOS.** A process that touches CoreBluetooth without `NSBluetoothAlwaysUsageDescription` in
its responsible app's Info.plist is killed by TCC. The engine is a child process of the `.app`, so
the responsible process is the app and the key belongs in the app's Info.plist. Tauri 2 merges an
`Info.plist` placed next to `tauri.conf.json` (`app/tauri/src-tauri/Info.plist`) into the bundle.
No entitlement is needed: the app is not sandboxed and not hardened-runtime signed
(`com.apple.security.device.bluetooth` only matters for sandboxed/hardened apps). Unsigned
(ad-hoc) builds: the first scan triggers the TCC prompt naming "OctaPro"; TCC keys the grant to
the code signature, so every new ad-hoc build may ask again; a denial maps to `PERMISSION_DENIED`
with a hint to System Settings > Privacy & Security > Bluetooth. Unverified on hardware.

**Windows.** WinRT backend (Windows 10 16299+ per bleak docs). The engine already runs without a
console (`CREATE_NO_WINDOW`, feature 006) and its asyncio loop runs on a plain worker thread (no
STA/GUI thread, so bleak's `allow_sta` caveat does not apply). The portable exe embeds the frozen
engine, so bleak and winrt ship inside it (size grows by a few MB; recorded in T028). Windows
privacy setting "Let apps control device radios"/Bluetooth access off -> `PERMISSION_DENIED` or
`ADAPTER_OFF`. **This gives Windows users a working amp connection over Bluetooth although the
Windows HID/USB transport (F-005) is still missing.**

**Config path.** `config.config_path()` has no Windows branch (it falls back to `~/.config`). The
remembered device needs a proper per-user location: `%APPDATA%\octapro\config.json` on Windows,
reading the old `~/.config/octapro/config.json` once if only that exists. The app's own choice
lives in a new `app` section (`app.transport`), so choosing Bluetooth in the app does not change
the CLI's default transport; `ble.address`/`ble.name` are shared with `octaproctl ble connect`.

## R9 Alternatives considered

| Option | For | Against | Verdict |
|---|---|---|---|
| **bleak in the engine (reuse `BleTransport`)** | live-verified code; protocol stays in Python (constitution: the app must not duplicate packet layouts); CLI and app share one transport; wheels exist for 3.15 on all OS | bigger frozen engine; pyobjc/winrt inside PyInstaller; TCC attribution via child process | **chosen** |
| btleplug (Rust) in the Tauri shell, bytes piped to the engine | no Python BLE stack in the bundle; TCC on the main process | a second transport implementation (reassembly, ACK filtering, session open) in Rust; a new byte-pipe API between shell and engine; CLI and app diverge | rejected |
| btleplug + protocol in Rust | fastest | duplicates packet layouts (forbidden) | rejected |
| SimpleBLE / simplepyble | C++ core | less used, no reason to leave working code; wheel availability for 3.15 unknown | rejected |
| Web Bluetooth in the WebView | no native code | not available in WebKitGTK or WKWebView | not possible |

## R10 Version: 0.2.0 (recommended) vs 0.1.2

0.2.0: a new user-visible transport and UI (indicator, dialog), engine API version 2 (app and
engine must match), changed disconnect semantics (replay). A pre-1.0 minor bump says "new
features, may need attention"; 0.1.2 would read as a bugfix and hide that Windows users can now
connect. The version files are bumped to 0.2.0 in this feature (T026); the tag (e.g.
`app-v0.2.0-alpha.1`) is a separate release task, not part of this feature.

## R11 What stays unverified on real hardware

- bleak with this amp from the **app** on any OS. The Python `BleTransport` was timed only for
  reads on macOS (2026-07-12/09-03); its write path most likely times out today (R1, from the
  Android app's evidence); Linux BlueZ and Windows WinRT with this amp never. The Android app's
  numbers come from Android's stack and may not carry over (R12 table).
- Pairing/bonding: the amp has been used without pairing (mini-program, nRF Connect); whether any
  OS insists on pairing is unknown; no pairing UI (D7).
- Real MTU on Linux/Windows (macOS saw 185) and whether the bridge supports long writes.
- That every write gets only ACK frames over BLE (the Android app's finding, for the commands it
  sends: session open, mute, phase, speaker type, master volume, gain, delay, HPF/LPF, EQ band /
  pass / reset, bridge; the link table, routing, presets, sensitivity, noise gate, sources, delay
  unit and the gain vector are not sent by it). The ack-only completion covers both cases anyway.
- The channel-block trailer checksum on live BLE reads (fixture-backed only, T001 widens it).
- Whether the amp answers `a515` over BLE, and its idle timeout; the 3 s master-read heartbeat is
  what the Android app runs with.
- Whether the 80 ms pacing gap is enough under bleak (it was found and tuned on Android).
- Real-world latency distribution in a car (RF noise, phone also connected), reconnect behaviour
  after the amp powers off/on, and macOS TCC attribution to the app for the engine child process.
- Behaviour when the vendor app (USB) and this app (BLE) talk to the amp at the same time.

## R12 The owner's Android app: field evidence about real Bluetooth delays

Read-only review on 2026-12-15 of the owner's private Android app (Kotlin, Android
`BluetoothGatt`, field-tested against the real amp). Summarised in our own words; numbers are
cited as "owner's Android app, field-tested". Nothing was copied.

| Topic | What the Android app does / learned | Our Python `BleTransport` today | Decision for 007 |
|---|---|---|---|
| Response timeout | 8 s, raised from 3 s: the real amp now and then acknowledges a write or answers a channel read slowly even at close range, and 3 s reported those as a dropped link | 5 s fixed | adaptive, floor 8 s, ceiling 20 s (R4) |
| Connect timeout | 10 s | 10 s (explicit `wait_for`) | keep 10 s |
| MTU | requests 185 before service discovery; Android stays at 23 otherwise; firmware never seen working below 185 (a channel read reply alone is 246 B) | relies on the OS (CoreBluetooth gave 185) | report `mtu`; warn below 185 (R2) |
| Session open | written fire-and-forget, then 300 ms settle (no `e0 a2` reply to wait for) | same idea, 400 ms settle | keep 400 ms (both work) |
| Write completion | writes complete on the GATT write acknowledgement; they get only short ACK frames, never an `e0 a2` reply | waits for an `e0 a2` frame -> likely 5 s timeout per write | complete on the GATT acknowledgement (FR-006); fix the CLI path too |
| Pacing | 80 ms minimum gap between consecutive GATT operations, after a field log showed reads fired 2-3 ms apart and then a master read stalling mid-reassembly until timeout | none | 80 ms gap in `BleTransport`, modelled in `ble-sim` (R4) |
| Bulk channel reads | the initial read is master, then CH1..CH10 one after another (each through the paced, serialised transport); no batching | `read_all` loop | progressive, paced, priority below writes (FR-019) |
| Keepalive | none over BLE; a master READ_BLOCK every 3 s keeps the link warm and syncs the knob volume; skipped while any control is busy | `a515` every 1 s | BLE heartbeat = master read, `max(3 s, 3 x block EWMA)`, skipped while writes are pending (R4) |
| Writes and confirmation | one latest-wins queue per control, 200 ms debounce of bursts, write then re-read the channel, and trust the re-read only if no newer value arrived; per-control busy indicator until confirmed | n/a | in-flight coalescing (R5), verify read after 1 s of quiet over BLE (R5) |
| Timeout vs lost | any transport timeout, or the OS disconnect callback, is treated as a lost link -> error screen | n/a (CLI) | timeout != lost; lost = disconnect callback or 2 failures and 30 s without a valid reply (R4) |
| Reconnect | none automatic: error screen with the message, Retry (same device) and a way back to scanning; Cancel while connecting | n/a | automatic with backoff for BLE (FR-020), plus manual Connect/Disconnect in the dialog |
| Permissions / adapter | requests Android runtime Bluetooth permissions before scanning; "scanning not available" when there is no LE scanner; platform exceptions shown on the error screen | n/a | typed error codes and sentences (FR-010) |
| Scan | filters on the device name, low-latency scan mode, de-duplicates by address | `ble scan` lists all with RSSI | dialog lists OctaPro first, others below (FR-022) |
| Visible state | busy dot per control, a "syncing" pill, a heartbeat dot that flashes on every successful poll, an error screen with a "copy log" of the hex BLE traffic | n/a | indicator + pending marks (FR-018, FR-021); "Copy log" in the Connection dialog from an engine ring buffer (FR-022) |

**Differences between the Android stack and bleak / CoreBluetooth / BlueZ / WinRT that matter:**

- **MTU.** Android needs an explicit MTU request (default ATT 23). CoreBluetooth, BlueZ and
  WinRT negotiate it themselves; bleak cannot request a value on most backends and reports it as
  `mtu_size` (on BlueZ the value can read 23 until the stack has acquired it). So we cannot
  "fix" a small MTU, only detect and report it.
- **Operation serialisation.** Android's GATT client rejects a second operation while one is
  outstanding, which forced the Android app to serialise everything; BlueZ, CoreBluetooth and
  WinRT queue internally, so a desktop client could issue back-to-back operations without an
  error. The 80 ms gap protects the amp's firmware, not the OS stack, so it applies to us too.
- **Write acknowledgement.** Android's write callback and bleak's `write_gatt_char(...,
  response=True)` both wait for the same ATT Write Response; the semantics carry over.
- **Disconnect detection.** Both report link loss through a callback driven by the BLE
  supervision timeout (peripheral-chosen, typically a few seconds); bleak's callback exists on all
  three backends. Neither stack gives a faster "lost" signal than that.
- **Connect.** Android connects with an explicit LE transport and no auto-connect; bleak's connect
  timeout only bounds discovery on some backends, hence the explicit 10 s `wait_for` already in
  `BleTransport`. CoreBluetooth has no connect timeout of its own.
- **Addresses.** Android, BlueZ and WinRT use the MAC address; macOS gives a per-host UUID. A
  remembered address is therefore not portable between computers or OSes; the name lookup is the
  fallback (FR-001).
- **Notifications.** Android needs an explicit CCCD descriptor write; bleak's `start_notify` does
  it. On reconnect bleak must stop the old subscription (duplicate callbacks, R2).
- **Permissions.** Android: runtime permissions (scan/connect; location on old versions). macOS:
  TCC prompt from the Info.plist text. Linux: none for the desktop user (BlueZ policy). Windows:
  the privacy switch for Bluetooth/radios. Each maps to `PERMISSION_DENIED` or `ADAPTER_OFF`.
- **Threading.** Android callbacks arrive on a binder thread and the app uses coroutines with a
  mutex; bleak runs on its own asyncio loop thread and `BleTransport` blocks the caller on it; our
  scheduler gives the same one-operation-at-a-time guarantee.
- **GATT cache.** Both Android and BlueZ cache services per device; a stale cache can make the
  `0xAE00` service "missing" after a firmware change. We report it as `DEVICE_NOT_FOUND` with the
  detail; the fix (forget the device in the OS) goes into app/README.

**Impact on D2/D3 numbers** (already folded into R3/R4/R5): transaction timeout floor 3 s -> 8 s,
ceiling 15 s -> 20 s; 80 ms pacing; BLE heartbeat = master read every >= 3 s (no `a515`); writes
complete on the GATT acknowledgement and are confirmed by a verify read; the level thresholds stay
(they are about what the user feels), with per-class thresholds and hysteresis so occasional slow
acknowledgements do not flap the indicator.

## T021 local freeze record (Linux)

`app/engine/build.sh` (PyInstaller, `uv sync --group freeze --extra ble`) on Linux froze the engine
at 19 MB (one-dir). The frozen `octapro-engine` answers `engine.hello` with `api_version 2`,
transports `usb, hid, fake, ble, ble-sim` and `ble: {available: true, backend: "bluezdbus"}` without
any adapter or hardware. The size before this change was not measured; macOS and Windows freezes
(CoreBluetooth / winrt backends) are proven only by the CI self-test (T028).
