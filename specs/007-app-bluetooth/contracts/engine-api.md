# Contract: engine API delta for feature 007 (api_version 2)

Base: specs/001-desktop-app-foundation/contracts/engine-api.md (api 1) plus the additions of
features 002 and 003. Everything not listed here is unchanged. Framing (JSON-RPC 2.0, one compact
object per line, stdout protocol only, logs on stderr) is unchanged.

## Why a version bump

- Replies may now arrive **out of request order** (device scheduler; pair by `id`).
- `device.connect {transport: "ble"}` is accepted (api 1 answered `UNSUPPORTED_TRANSPORT`).
- `event.connection` can carry new reasons; new error codes exist.

App and engine ship together; each refuses the other's version on mismatch, as before.

## Request handling

- **Engine-local** (answered on the request thread, never wait for the amp): `engine.hello`,
  `engine.shutdown`, `device.status`, `link.stats`, `link.log`, `settings.get`, `settings.set`,
  `requests.cancel`, `events.subscribe`. `ble.scan` runs on its own thread (no device needed).
- **Device** (queued): every read and write method, `device.connect`, `device.disconnect`.
  Priorities: P0 writes/operations (FIFO), P1 `channel.read`/`master.read` (normal), P2
  `channel.read {priority:"bulk"}` and `channel.read_all` (one job per channel), P3 heartbeat
  (USB/hid: `a515` keepalive; BLE/ble-sim: master READ_BLOCK, no `a515`).
  A request submitted earlier at a higher or equal priority is always executed first.
- On link loss: the current transaction fails, every queued device request fails with
  `NOT_CONNECTED` immediately, `event.connection {state:"disconnected", reason}` follows.

## engine.hello (changed result)

```
{api_version: 2, engine_version, methods: [...], platform,
 transports: ["usb","hid","fake","ble","ble-sim"],
 ble: {available: bool, backend: "bluezdbus"|"corebluetooth"|"winrt"|null, error: str|null},
 link_sim: str|null}          # the active LinkProfile in string form, or null
```

`ble` is computed by importing bleak and `bleak.backends.<platform>` lazily; it never touches an
adapter, scans or triggers an OS permission prompt.

## device.connect (changed params)

`{transport: "usb"|"hid"|"fake"|"ble"|"ble-sim", device_index?: int, address?: str}`

- `ble` without `address`: the remembered `ble.address` from the config, else name lookup
  (`ble.name`, default `AB OctaPro BLE`).
- Errors: `DEVICE_NOT_FOUND`, `ADAPTER_OFF`, `PERMISSION_DENIED`, `BLE_UNAVAILABLE`, `TIMEOUT`,
  `BUSY` (as before).
- Result unchanged plus `address` (BLE only, shortened to the last 2 octets in logs but full in
  this result, which goes only to the app) and `mtu` (BLE/ble-sim, else null).
- BLE write semantics: a write request completes when the GATT write is acknowledged (no protocol
  reply exists over BLE); the write methods' results are unchanged (`sent`, `applied`,
  `packet_hex`).

## New methods

| Method | Params | Result |
|---|---|---|
| `ble.scan` | `{seconds?: 1..30 (default 6), transport?: "ble"\|"ble-sim" (default `ble`; `ble-sim` lists the simulated devices below)}` | `{devices: [{address, name, rssi: int\|null, is_octapro: bool}]}` sorted: OctaPro first, then by rssi desc. `BUSY` while connected over BLE. |
| `settings.get` | `{}` | `{transport: "usb"\|"ble", ble: {address: str\|null, name: str}}` (the `app` section and shared `ble` section of the per-user config) |
| `settings.set` | any subset of the `settings.get` shape | the new `settings.get` result; `transport` must be `usb` or `ble` |
| `link.stats` | `{}` | see below |
| `link.log` | `{max_lines?: 1..300 (default 300)}` | `{lines: [str]}` newest last: timestamped packet hex, frame events (ack, stale, resync, bad trailer), timeouts, connection events; BLE addresses shortened to the last 2 octets |
| `requests.cancel` | `{ids: [int]}` | `{cancelled: [int]}`; each cancelled request is answered with `CANCELLED`. In-flight requests are not cancelled. |

`channel.read` gains optional `priority: "normal"|"bulk"` (default `normal`).

## link.stats / event.link

```
{transport, level: "good"|"slow"|"very_slow"|"stalled", level_class: "op"|"block",
 rtt_ms,                                                     # EWMA of level_class (what the UI shows)
 op:    {last_ms, ewma_ms, p95_ms, max_ms, samples},         # writes (reply or GATT ack), replies < 64 B
 block: {last_ms, ewma_ms, p95_ms, max_ms, samples},         # READ_BLOCK; numbers or null
 in_flight_ms: int|null, queue_depth, timeout_ms, heartbeat_interval_ms,
 timeouts_total, stale_frames, reconnects, mtu: int|null, mtu_low: bool, simulated: bool,
 conn: {disconnects, reconnects, avg_reconnect_s: float|null, longest_outage_s: float|null,
        uptime_s: float|null,        # current link uptime, null while disconnected
        last: {cause, uptime_s, rtt_ms: int|null, reconnect_s: float|null}|null}}  # FR-029
```

`conn` (additive within api 2, FR-029) counts unplanned outages: `disconnects` = lost links (user
disconnects excluded), `reconnects` = successful connects that ended an outage, time to reconnect
= loss to the next `connected` event. `link.log` also carries one line per disconnect
(`link down cause=<cause> uptime=<s> last_rtt=<ms>`) and per reconnect (`link up after <s>`).
Causes: `os_disconnect` (reason `lost`), `failure_count` (reason `timeout`), `silence_watchdog`
(reason `no_reply`), `user` (reason `requested`).

`event.link` (topic `link`) carries the same object; sent on every level change and otherwise at
most once per second while connected. Only connected states emit it.

## event.connection (extended)

States unchanged (`connecting`, `connected`, `disconnected`). New `reason` values: `lost` (bleak
disconnect callback), `no_reply` (no valid reply for 30 s), `timeout` (USB rule, unchanged),
`requested`, and the exception kind on a failed connect. `transport` as before.

## Error codes (added)

| Code | Name | Meaning | UI sentence (contracts/link-ui.md) |
|---|---|---|---|
| -32010 | BLE_UNAVAILABLE | bleak or its OS backend is not available in this build | "Bluetooth support is not available in this build." |
| -32011 | ADAPTER_OFF | no Bluetooth adapter, or it is switched off | "Bluetooth is off or no adapter was found." |
| -32012 | PERMISSION_DENIED | the OS denied Bluetooth access | "Bluetooth access was denied. Allow OctaPro in the system privacy settings." |
| -32013 | CANCELLED | a queued request was cancelled | (not shown) |
| -32002 | DEVICE_NOT_FOUND (existing) | no such device / connect failed | "Amplifier not found. Is it switched on and in range?" |
| -32003 | TIMEOUT (existing) | no valid reply within the ceiling | "The amplifier did not answer in time." |

Every error has `data.detail` (English, for the log and the dialog's tooltip).

## Simulation switches (engine start)

- `OCTAPRO_LINK_SIM=<profile>` or `--link-sim <profile>`; profile fields in spec FR-011.
- Refused (engine exits with code 2 and a stderr message) when combined with a real `usb` or `ble`
  connect: `device.connect` answers `FORBIDDEN` with `detail: "link simulation is only allowed
  with fake, hid and ble-sim"`.
- Repeated drops (FR-029): profile key `disconnect_every=MIN..MAX` (seconds, or one number); each
  connection draws its life time uniformly from the range using the profile seed (shared across
  reconnects, so the sequence is deterministic); `ble-sim` keeps its amp state across reconnects.
  `connect_ms=N` makes every open take N ms (a reconnect is then visibly in progress).
- `OCTAPRO_LINK_LOG=<file>`: every link-log line is also appended to the file (VM scenarios read
  the packets of `ble-sim` runs from it; addresses are shortened as in `link.log`).
- `ble-sim` scan results: `AB OctaPro BLE` `00:00:5E:00:53:01` rssi -58, `AB OctaPro BLE`
  `00:00:5E:00:53:02` rssi -81, `Other device` `00:00:5E:00:53:10` rssi -70.

## Example (out-of-order replies)

```
> {"jsonrpc":"2.0","id":7,"method":"channel.read","params":{"ch":4,"priority":"bulk"}}
> {"jsonrpc":"2.0","id":8,"method":"channel.set_gain","params":{"ch":2,"db":-6.0}}
< {"jsonrpc":"2.0","id":8,"result":{"sent":true,"applied":{"ch":2,"db":-6.0},"packet_hex":"..."}}
< {"jsonrpc":"2.0","id":7,"result":{"ch":4,...}}
```
(id 7 was still queued when id 8 arrived; the write went first.)
