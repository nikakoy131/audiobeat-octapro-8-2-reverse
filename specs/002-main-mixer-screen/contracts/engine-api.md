# Contract: octapro engine API (sidecar), api_version 1 — additions for the main window

Base contract (unchanged, summarised): the engine (`octapro-engine`, or `uv run python -m
octapro.engine`) reads JSON-RPC 2.0 requests from stdin and writes replies and events to stdout,
one compact JSON object per line; stderr is diagnostics only; EOF = shutdown. Requests are handled
in order, one reply per id; events have no id. Error codes: −32700 PARSE_ERROR, −32600
INVALID_REQUEST, −32601 METHOD_NOT_FOUND, −32602 INVALID_PARAMS (`data.field`), −32001
NOT_CONNECTED, −32002 DEVICE_NOT_FOUND, −32003 TIMEOUT, −32004 OUT_OF_RANGE (`data.message` =
builder text), −32005 FORBIDDEN, −32006 TRANSPORT_ERROR, −32007 UNSUPPORTED_TRANSPORT, −32008
BUSY. Every write accepts `dry_run` (default false; with true nothing is sent and it works while
disconnected) and returns `WriteResult {sent, applied, packet_hex}` (packet = full 256 bytes,
lowercase hex). `ch` outside 1..10 → −32602 before any builder runs.

Compatibility: all changes below are **additive** (new methods, one new optional result field),
so `api_version` stays **1**. `engine.hello.methods` MUST list every method of both tables.

## Existing methods (feature 001)

| method | params | builder / parser |
|---|---|---|
| `engine.hello` | `{}` → `{api_version: 1, engine_version, methods, transports, platform}` | — |
| `engine.shutdown` | `{}` | — |
| `device.connect` | `{transport: "usb"\|"hid"\|"fake", device_index?: int}` → `{state, transport, firmware, device_count}` | transport `open()` |
| `device.disconnect` / `device.status` | `{}` | — |
| `channel.read` | `{ch, include_raw?}` → ChannelState | `build_read_channel` + `parse_channel_block` |
| `master.read` | `{}` → MasterState | `build_read_channel(0)` + `parse_master_block` |
| `eq.set_band` | `{ch, band, freq_hz, gain_db, q}` | `build_eq_band` |
| `eq.set_bypass` | `{ch, on}` | `build_eq_pass` |
| `eq.reset` | `{ch}` (single channel only in 002; superseded by 003, which adds `{all: true}` in api 1) | `build_eq_reset` |
| `channel.set_gain` | `{ch, db}` | `build_channel_gain` |
| `channel.set_mute` | `{ch, on}` | `build_mute` |
| `channel.set_phase` | `{ch, inverted}` | `build_phase` |
| `xover.set_hpf` / `xover.set_lpf` | `{ch, freq_hz, slope_db_oct, type}` | `build_hpf` / `build_lpf` |
| `master.set_volume` | `{db}` | `build_write_master_volume` |
| `events.subscribe` | `{topics: ["knob","connection"]}` | poller |

## New methods (feature 002)

| method | params | result | builder | errors |
|---|---|---|---|---|
| `channel.read_all` | `{}` | `{channels: ChannelState[10]}` (CH1..CH10, ten READ_BLOCKs in channel order) | `build_read_channel` + `parse_channel_block` | −32001, −32003 (whole request fails; no partial result) |
| `channel.set_delay` | `{ch, ms, dry_run?}` | WriteResult, `applied {ch, ms}` | `build_channel_delay` | −32004 outside 0..20.01 |
| `channel.set_speaker_type` | `{ch, type: "hf"\|"mf"\|"lf"\|"mhf"\|"mlf"\|"ff", dry_run?}` | WriteResult, `applied {ch, type, code}` | `build_speaker_type(ch, speaker_type_code(type))` | −32602 unknown type |
| `channel.solo` | `{ch, on: bool, dry_run?}` | WriteResult + `packets_hex` (9 packets, channel order, soloed channel skipped); `applied {ch, on, muted_channels: [...]}` | `commands.write.solo_packets(ch, on)` | if a packet fails mid-way: −32006/−32003 with `data.sent_count` |
| `master.set_mute` | `{on: bool, dry_run?}` | WriteResult, `applied {on}` | `build_mute(0, on)` (selector `0x0d`) | — |
| `source.set_low` | `{source: "high_level"\|"low_level"\|"optical"\|"usb_audio", dry_run?}` | WriteResult, `applied {source, code}` | `build_source_low(code)` | −32602 unknown source |
| `source.set_high` | `{source: "bluetooth"\|"usb_disk", dry_run?}` | WriteResult, `applied {source, code}` | `build_source_high(code)` | −32602 |
| `link.set` | `{groups: int[][], leaders?: int[], dry_run?}` (`[]` = no links; feature 004: `leaders` has one channel per group, the entry that holds the mask, default the lowest) | WriteResult, `applied {groups}` (normalised: sorted, groups of ≥ 2) | `build_link(groups)` / `build_link_reset()` | −32004 for overlapping groups, channels outside 1..10, groups of one |
| `channel.set_gains` | (feature 004, additive) `{gains_db: number[10], dry_run?}` | WriteResult, `applied {gains_db}` | `build_gain_vector(gains)` (CMD 0x2c) | −32602 not 10 numbers, −32004 a gain outside −60..0 |
| `delay.set_unit` | `{unit: "ms"\|"cm"\|"inch", dry_run?}` | WriteResult, `applied {unit, code}` | `build_delay_unit(code)` | −32602 |

Not exposed (MUST NOT be added in this feature): factory reset, preset save/recall, routing,
bridge, sensitivity, noise gate, EQ reset of all channels, any raw packet method. No new method
can address channel 0 except `master.set_mute` (selector `0x0d` only).

## Golden transcripts (new files under `tests/golden/engine/`, fake transport)

- `mixer_writes.jsonl`: hello (methods list includes the new ones), connect fake, one dry-run and
  one real call of each new write method with the exact `packet_hex` of the builder.
- `mixer_solo.jsonl`: `channel.solo {ch: 3, on: true}` → 9 packets equal to `solo_packets(3,
  True)`; then `on: false`.
- `mixer_errors.jsonl`: unknown speaker type, unknown source, overlapping link groups, delay 25 ms,
  `ch: 0` for `channel.set_delay` → the documented error codes; the engine keeps running.
- `mixer_read_all.jsonl`: `channel.read_all` → ten ChannelState objects matching ten single
  `channel.read` replies.

## Example

```jsonl
> {"jsonrpc":"2.0","id":7,"method":"channel.set_speaker_type","params":{"ch":3,"type":"hf","dry_run":true}}
< {"jsonrpc":"2.0","id":7,"result":{"sent":false,"applied":{"ch":3,"type":"hf","code":1},"packet_hex":"e0a20500b70330 01cb…"}}
> {"jsonrpc":"2.0","id":8,"method":"master.set_mute","params":{"on":true,"dry_run":true}}
< {"jsonrpc":"2.0","id":8,"result":{"sent":false,"applied":{"on":true},"packet_hex":"e0a20500b7000d01a5…"}}
```
(The hex in this example is shortened and spaced for reading; golden files hold the exact
512-character strings.)
