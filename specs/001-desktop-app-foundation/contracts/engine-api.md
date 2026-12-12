# Contract: octapro engine API (sidecar), api_version 1

> **Historical (superseded by features 002 and 003).** This document describes the foundation
> prototype. The Slint prototype and the crates and web files built only for it (`crates/eq-math`,
> `proto-slint`, `shell-connect`, `eq-web`, `metrics-web`, `src/eq-graph.ts`) were removed or
> replaced; the current window, engine methods and dialogs are specified in
> `specs/002-main-mixer-screen/` and `specs/003-app-dialogs/`. Read it as decision history.

Transport: the engine process (`octapro-engine`, or `uv run python -m octapro.engine` in dev)
reads JSON-RPC 2.0 requests from **stdin** and writes replies and events to **stdout**, one
compact JSON object per line, UTF-8, `\n`-terminated. **stderr** carries human/diagnostic logs
only and is never parsed. The engine flushes after every line. EOF on stdin = shutdown.

Command line: `octapro-engine [--log-level debug|info|warning] [--research-log PATH]`.
No other arguments; all device options come through `device.connect`.

## Framing rules

1. Requests are processed strictly in arrival order; exactly one reply per request id.
2. Events (`event.*`) have no `id` and may be interleaved between replies at any time.
3. A line that is not valid JSON → error reply with `id: null`, code `-32700`; the engine keeps
   running. A valid JSON object that is not a valid request → `-32600`.
4. Unknown method → `-32601`. Missing/ill-typed params → `-32602` with `data.field`.
5. Max line length 64 KiB; longer lines → `-32600` and the line is discarded.

## Error codes

| code | name | when |
|---|---|---|
| -32700 | PARSE_ERROR | line is not JSON |
| -32600 | INVALID_REQUEST | not a JSON-RPC 2.0 request object |
| -32601 | METHOD_NOT_FOUND | unknown method |
| -32602 | INVALID_PARAMS | missing / wrong type params |
| -32001 | NOT_CONNECTED | device method while not connected |
| -32002 | DEVICE_NOT_FOUND | `DeviceNotFound` from the transport |
| -32003 | TIMEOUT | `TransportTimeout` |
| -32004 | OUT_OF_RANGE | builder `ValueError` (vendor-app ranges); `data.message` = builder text |
| -32005 | FORBIDDEN | a write the safety rules forbid (e.g. channel 0 for DSP writes / flags) |
| -32006 | TRANSPORT_ERROR | any other transport/OS error (`data.detail`) |
| -32007 | UNSUPPORTED_TRANSPORT | transport kind not allowed (`ble` in api 1) or not available on this OS |
| -32008 | BUSY | `device.connect` while connecting/connected to a different target |

## Methods

Every write method accepts `dry_run` (bool, default false) and returns a `WriteResult`
(`{"sent", "applied", "packet_hex"}`, see data-model.md). `packet_hex` is the full 256-byte packet
as lowercase hex without spaces. Every write uses the existing builder named in the table — the
engine never builds packets itself.

| method | params | result | builder / parser |
|---|---|---|---|
| `engine.hello` | `{}` | `{api_version: 1, engine_version: str, methods: [str], transports: [str], platform: str}` | — |
| `engine.shutdown` | `{}` | `{}` then the engine closes the device and exits 0 | — |
| `device.connect` | `{transport: "usb"\|"hid"\|"fake", device_index?: int=0}` | `{state: "connected", transport, firmware: str\|null, device_count: int}` | transport `open()` (sends session-open) |
| `device.disconnect` | `{}` | `{state: "disconnected"}` | transport `close()` |
| `device.status` | `{}` | `{state, transport: str\|null, api_version: 1, device_count: int\|null}` | — |
| `channel.read` | `{ch: 1..10, include_raw?: bool}` | `ChannelState` | `build_read_channel` + `parse_channel_block` |
| `master.read` | `{}` | `MasterState` | `build_read_channel(0)` + `parse_master_block` |
| `eq.set_band` | `{ch: 1..10, band: 1..31, freq_hz, gain_db, q, dry_run?}` | `WriteResult` | `build_eq_band` |
| `eq.set_bypass` | `{ch, on: bool, dry_run?}` | `WriteResult` | `build_eq_pass` |
| `eq.reset` | `{ch, dry_run?}` | `WriteResult` | `build_eq_reset` (single channel; "all" was not exposed in 001; superseded by 003, which adds `{all: true}` in api 1) |
| `channel.set_gain` | `{ch, db, dry_run?}` | `WriteResult` | `build_channel_gain` |
| `channel.set_mute` | `{ch, on: bool, dry_run?}` | `WriteResult` | `build_mute` |
| `channel.set_phase` | `{ch, inverted: bool, dry_run?}` | `WriteResult` | `build_phase` |
| `xover.set_hpf` | `{ch, freq_hz, slope_db_oct, type, dry_run?}` | `WriteResult` | `build_hpf` |
| `xover.set_lpf` | `{ch, freq_hz, slope_db_oct, type, dry_run?}` | `WriteResult` | `build_lpf` |
| `master.set_volume` | `{db, dry_run?}` | `WriteResult` | `build_write_master_volume` |
| `events.subscribe` | `{topics: ["knob","connection"]}` | `{topics: [...]}` | starts/updates the poller |

`ch` outside 1..10 → `-32602` (never reaches a builder); channel 0 is not addressable by any
write in api 1 (`master.set_volume` is the only CH0 write).

## Events

| event | params | when |
|---|---|---|
| `event.connection` | `{state, transport: str\|null, reason?: str}` | every engine state change |
| `event.knob` | `KnobEvent` (data-model.md) | on subscribe, then on change (poller, every `keepalive_interval_s`) |
| `event.log` | `{level: "warning"\|"error", message}` | only for conditions the UI should show (e.g. `warn_unknown` hits); never for debug |

The poller always runs while connected (it is the keepalive); `events.subscribe` only controls
which events are emitted. Three keepalive timeouts in a row → `event.connection
{state:"disconnected", reason:"timeout"}` and the transport is closed.

## Example transcript (golden-file style)

```jsonl
> {"jsonrpc":"2.0","id":1,"method":"engine.hello","params":{}}
< {"jsonrpc":"2.0","id":1,"result":{"api_version":1,"engine_version":"<ver>","methods":[...],"transports":["usb","hid","fake"],"platform":"linux"}}
> {"jsonrpc":"2.0","id":2,"method":"device.connect","params":{"transport":"fake"}}
< {"jsonrpc":"2.0","method":"event.connection","params":{"state":"connecting","transport":"fake"}}
< {"jsonrpc":"2.0","method":"event.connection","params":{"state":"connected","transport":"fake"}}
< {"jsonrpc":"2.0","id":2,"result":{"state":"connected","transport":"fake","firmware":"<banner>"}}
> {"jsonrpc":"2.0","id":3,"method":"eq.set_band","params":{"ch":1,"band":18,"freq_hz":1000,"gain_db":6.0,"q":1.0,"dry_run":true}}
< {"jsonrpc":"2.0","id":3,"result":{"sent":false,"applied":{"ch":1,"band":18,"freq_hz":1000.0,"gain_db":6.0,"q":1.0},"packet_hex":"e0a20a00b7011900007a44b40a2d…"}}
> {"jsonrpc":"2.0","id":4,"method":"eq.set_band","params":{"ch":1,"band":18,"freq_hz":1000,"gain_db":15,"q":1.0}}
< {"jsonrpc":"2.0","id":4,"error":{"code":-32004,"message":"OUT_OF_RANGE","data":{"message":"EQ gain (dB) 15 outside -12..12"}}}
```

(`>` = client→engine, `<` = engine→client; the markers are not part of the wire format. Golden
files under `tests/golden/engine/*.jsonl` use exactly this two-character prefix so one file holds
both directions; `<ver>`, `<banner>` and `packet_hex` values in real golden files are concrete.
The EQ example packet is the live-captured "band 18 (1 kHz) +6.0 dB" from `build_eq_band`'s
docstring.)

## Compatibility

- `api_version` is bumped for any breaking change (removed/renamed method, changed field type or
  meaning). Additive changes (new method, new optional param, new result field) keep the version.
- Clients MUST refuse to operate on a different `api_version` and show the mismatch (spec edge
  case). The Rust `engine-client` implements this check.
