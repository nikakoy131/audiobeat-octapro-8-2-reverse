# Contract: octapro engine API (sidecar), api_version 1 — additions for the dialogs

Base contract (unchanged, summarised; full list of existing methods in research.md A5): JSON-RPC
2.0 over stdio, one compact JSON object per line, requests handled in order, events without id.
Every device write accepts `dry_run` (default false; true = nothing sent, works while disconnected
unless the method must read first) and returns `WriteResult {sent, applied, packet_hex,
packets_hex?}` with full 256-byte packets in lowercase hex. `ch` outside 1..10 → −32602 before any
builder runs; builder `ValueError` → −32004 OUT_OF_RANGE with the builder text.
`preset.export` is a file write, not a device write: it ignores `dry_run` and always writes the file, and
it requires an absolute path (relative → −32009). `preset.import` accepts any readable path (relative
included); only the device packets honour `dry_run`.

Compatibility: every change below is **additive** (new methods, one new optional param, one new
result field, one new event topic, one new error code), so `api_version` stays **1**.
`engine.hello.methods` MUST list every method.

## Changed (additive)

| item | change |
|---|---|
| ChannelState (`channel.read`, `channel.read_all`) | new field `routing: {row_hex, levels}` (data-model.md RoutingState) from `routing_row_from_block` + `routing_levels` |
| `eq.reset` | params `{ch}` (as before) **or** `{all: true}` → `build_eq_reset(EQ_RESET_ALL)`; both or neither → −32602 |
| `events.subscribe` | new topic `"progress"` |
| error codes | new −32009 FILE_ERROR (`data.message`) |

## New methods

| method | params | result | builder / helper | errors |
|---|---|---|---|---|
| `routing.set` | `{ch, changes: {<crosspoint>: int 0..100}, dry_run?}` | WriteResult, `applied {ch, changes, row_hex, levels}` (the new row) | fresh READ_BLOCK of `ch` → `routing_row_from_block` → `build_routing_row(ch, row, changes)`; reads even in dry run (like the CLI) | −32001 when disconnected (also dry run), −32004 unknown name / level outside 0..100 / empty changes |
| `bridge.set` | `{on: bool, dry_run?}` | WriteResult, `packets_hex` = [link reset, bridge], `applied {on}` | `build_link_reset()`, `build_bridge(on)` | if the second packet fails: −32006/−32003 with `data.sent_count` |
| `preset.save` | `{slot: 1..6, dry_run?}` | WriteResult, `applied {slot}` | `build_preset_save(slot)` | −32004 slot outside 1..6 |
| `preset.recall` | `{slot: 1..6, dry_run?}` | WriteResult, `packets_hex` = [recall, link reset], `applied {slot}` | `build_preset_recall(slot)`, `build_link_reset()` | −32004; partial failure with `data.sent_count` |
| `preset.export` | `{path: str}` (absolute) | ExportResult `{path, bytes, channels: 10}` | READ_BLOCK CH1..10 → `channel_payload_to_dat_block` → `serialize_dat`; file written only after all ten reads succeeded | −32001, −32003, −32009 (relative path, cannot write) |
| `preset.import` | `{path: str, dry_run?}` | ImportResult `{sent, packet_count, digest, channels, skipped}` | `parse_dat` (validation first; nothing is sent on failure) → `dat_channel_packets(ch)` for every channel in file order; `event.progress` every 10 packets and at the end | −32009 unreadable/invalid; −32001; transport failure mid-way −32006/−32003 with `data.sent_count` |
| `sensitivity.set` | `{level: "6v"\|"20v"\|"36v", dry_run?}` | WriteResult, `applied {level, code}` | `build_sensitivity(code)` | −32602 unknown level |
| `noise_gate.measure` | `{dry_run?}` | WriteResult + `threshold_db` (null in dry run) | `build_noise_gate_get()`, then master READ_BLOCK → `noise_gate_db` | −32001 |
| `noise_gate.set_threshold` | `{db: number, dry_run?}` | WriteResult, `applied {db}` | `build_noise_gate_set(db)` | −32004 outside −100..0 (engine window, our choice, research C8) |
| `noise_gate.set_enabled` | `{on: bool, dry_run?}` | WriteResult, `applied {on}` | `build_noise_gate_onoff(on)` | — |

**Not exposed** (MUST NOT be added): factory reset, firmware update / update mode, any raw-packet
method, any channel flag at channel 0 other than the existing `master.set_mute`, any CMD `0x0a`
at channel 0. `preset.import` never sends routing.

## Golden transcripts (new files under `tests/golden/engine/`, fake transport)

- `dialogs_writes.jsonl`: hello (methods list includes the new ones), connect fake, dry-run and
  real call of `routing.set` (CH3 `{"HL-3": 40}`), `bridge.set` on/off, `preset.save 3`,
  `preset.recall 3`, `sensitivity.set` each level, `noise_gate.measure`,
  `noise_gate.set_threshold -80`, `noise_gate.set_enabled false`, `eq.reset {all: true}`, with
  the exact builder `packet_hex`/`packets_hex`; a `channel.read` after `routing.set` shows the new
  level (stateful fake).
- `dialogs_presets.jsonl`: save M3, change CH1 gain, recall M3 → `channel.read 1` shows the old
  gain; `master.read` shows `preset_slot` 3.
- `dialogs_files.jsonl`: `preset.export` to a temp path (the test substitutes the path), then
  `preset.import` dry run and real → `packet_count` and `digest` equal those of
  `dat_channel_packets` over the same file; `event.progress` lines.
- `dialogs_errors.jsonl`: `routing.set` with unknown name / level 101 / empty changes,
  `preset.save 7`, `sensitivity.set "12v"`, `noise_gate.set_threshold 5`, `eq.reset {}`,
  `preset.import` of a missing file, `preset.export` with a relative path →
  documented error codes; the engine keeps running; no packet was sent for any of them. The short-file `preset.import`
  case is covered by a unit test (`tests/test_engine_dialogs.py::test_file_errors`), not by a transcript.

## Example

```jsonl
> {"jsonrpc":"2.0","id":9,"method":"bridge.set","params":{"on":true,"dry_run":true}}
< {"jsonrpc":"2.0","id":9,"result":{"sent":false,"applied":{"on":true},"packets_hex":["e0a21c00b7002101…c6…","e0a21c00b7002801…4d…"],"packet_hex":"e0a21c00b7002801…4d…"}}
> {"jsonrpc":"2.0","id":10,"method":"routing.set","params":{"ch":3,"changes":{"HL-3":40}}}
< {"jsonrpc":"2.0","id":10,"result":{"sent":true,"applied":{"ch":3,"changes":{"HL-3":40},"row_hex":"0000a8…","levels":{"HL-1":0,"HL-2":0,"HL-3":40,…}},"packet_hex":"e0a22000b703…"}}
```
(The hex is shortened for reading; golden files hold the exact 512-character strings.)
