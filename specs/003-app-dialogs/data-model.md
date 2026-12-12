# Data Model: dialogs of the desktop app

Field names are `snake_case` in JSON (engine API) and in TypeScript state. Shapes from features
001/002 are summarised in research.md A5; additions here are marked **new**.

## Engine-side shapes (JSON)

### RoutingState (**new**, optional field `routing` of ChannelState)
| field | type | rule |
|---|---|---|
| `row_hex` | str | 58 lowercase hex chars = READ_BLOCK data `[0:29]` (the CMD 0x20 row) |
| `levels` | object | crosspoint name → int 0..100 or null (byte without the `0x80` flag); names `HL-1..HL-6`, `LL-1..LL-6`, `BT-L`, `BT-R`, `UDISK-L`, `UDISK-R`, `OPT-L`, `OPT-R`, `USB-L`, `USB-R` (`packet.routing_levels`) |

`channel.read` and `channel.read_all` include it whenever the block holds the row (always for a real READ_BLOCK response; blocks shorter than the row omit it). Additive field.

### MasterState (unchanged)
`{volume_db, preset_slot: 1..6 | null, noise_gate_db, firmware}`.

### WriteResult (unchanged shape)
`{sent, applied, packet_hex, packets_hex?}`; `packets_hex` is used by the composite methods
`bridge.set` (2 packets), `preset.recall` (2 packets). `packet_hex` = the last packet.

### ImportResult (**new**, reply of `preset.import`)
| field | type | note |
|---|---|---|
| `sent` | bool | false for dry run |
| `packet_count` | int | number of packets (all channels, routing excluded) |
| `digest` | str | sha256 hex of the concatenated packets in send order (golden-checkable) |
| `channels` | int[] | channels present in the file (1..10) |
| `skipped` | str[] | builder refusals logged by `dat_channel_packets` (e.g. a filter outside range) |

### ExportResult (**new**, reply of `preset.export`)
`{path: str, bytes: int (2387), channels: 10}`.

### ProgressEvent (**new**, `event.progress`)
`{op: "preset.import", done: int, total: int}`; emitted every 10 packets and at the end; only to
clients subscribed to topic `"progress"`.

### Enumerations (**new**)
| name | values | builder code |
|---|---|---|
| sensitivity | `6v 20v 36v` | 0..2 |
| preset slot | 1..6 | `build_preset_save/recall(slot)` |

### Errors (**new**)
−32009 FILE_ERROR: file cannot be read/written or is not a valid preset file (`data.message`).

## UI-side state (TypeScript, `app/tauri/src/store.ts`) — additions to MixerState

| field | type | initial / source |
|---|---|---|
| `view` | `"eq" \| "route"` | `"eq"`; Route pill |
| `route_sel` | `{ch: 1..10, col: 1..14} \| null` | null; matrix cell selection |
| `dialog` | DialogState \| null | null |
| `session` | `{bridged: bool, sensitivity: "6v"\|"20v"\|"36v", gate_on: bool}` | `{false, "6v", true}`, reset on every connect |
| `master.preset_slot` | 1..6 \| null | `master.read` |
| `master.noise_gate_db` | float | `master.read` / `noise_gate.measure` |
| `engine_version` | str | `engine.hello` |
| `app_version` | str | Tauri app version (`tauri.conf.json` `version`) |
| `channels[n].routing` | RoutingState | `channel.read(_all)`, `routing.set` applied |

### DialogState (discriminated union on `kind`)
| kind | extra fields |
|---|---|
| `option_menu` | `sub: null \| "language"` |
| `sensitivity` | — (reads `session.sensitivity`) |
| `noise_gate` | `text: str` (field content), `message: str \| null` |
| `fw_version`, `sw_version` | — |
| `bridge` | `pending: bool` (box state, starts at `session.bridged`) |
| `save`, `load` | `message: str \| null` (e.g. "Exported 2387 bytes", "Imported 362 packets", "3 / 362", error) , `busy: bool` |
| `eq_reset` | — (target from `selected_ch`) |

### Matrix column model
| c | label | name (High Level) | name (other low sources, per research C4) | colour |
|---|---|---|---|---|
| 1..6 | IN-1..IN-6 | `HL-c` | `LL-c` (working default; Optical/USB audio per T006) | odd orange, even blue |
| 7..14 | BT-L, BT-R, UDISK-L, UDISK-R, OPT-L, OPT-R, USB-L, USB-R | same name | same name | L orange, R blue |

### Actions (store reducer inputs) — new
| action | state change | engine call(s) |
|---|---|---|
| `toggle_route_view` | `view` | none |
| `select_route_cell(ch, col)` | `route_sel` | none |
| `set_route(ch, col, pct)` | `channels[ch].routing` from reply | `routing.set {ch, changes: {name: clamp(pct, 0, 100)}}` |
| `open_dialog(kind)` / `close_dialog` | `dialog` | none |
| `set_sensitivity(level)` | `session.sensitivity` | `sensitivity.set` |
| `noise_gate_get` | `master.noise_gate_db`, `dialog.text` | `noise_gate.measure` |
| `noise_gate_set(text)` | `dialog.text` (clamped) | `noise_gate.set_threshold` (nothing on invalid text) |
| `toggle_gate` | `session.gate_on` | `noise_gate.set_enabled` |
| `bridge_ok` | `session.bridged`, `groups = []` | `bridge.set {on}` only if changed |
| `preset_save(slot)` | `master.preset_slot`; close | `preset.save` then `master.read` |
| `preset_recall(slot)` | `groups = []`, all values; close | `preset.recall` then `master.read`, `channel.read_all` |
| `preset_export` | `dialog.message` | file dialog → `preset.export` |
| `preset_import` | `dialog.message`, progress; all values | file dialog → `preset.import` → `master.read`, `channel.read_all` |
| `eq_reset(scope: "current" \| "all")` | close; re-read | `eq.reset {ch}` + `channel.read {ch}` / `eq.reset {all: true}` + `channel.read_all` |

Rules: every action that calls the engine is ignored unless connected (FR-004); the dialog shows
"not connected". No action can target channel 0, factory reset or firmware update.

### State transitions (dialogs)
```text
none ──click Option──► option_menu ──hover Language──► option_menu(sub=language)
  ▲         │ Escape / outside / pick (disabled entries: no-op, menu stays)
  │         ▼
  ├── sensitivity | noise_gate | fw_version | sw_version (from the menu)
  ├── bridge (Bridge) | save (Save) | load (Call) | eq_reset (EQ RST)
  └──────────── × / Cancel / completed action ◄──────────────────────────
```
While `dialog` is not null, every main-window control ignores input (the blocker layer).

## Layout entities (`app/shared/layout.json`, version 3, additive)

| field | meaning |
|---|---|
| `elements.<id>.baselines` | **new** optional list of baseline names the element is compared in; absent = `["connected", "disconnected"]` |
| dialog element ids | `dlg_<kind>` (frame), `dlg_<kind>_title`, `dlg_<kind>_close`, plus per dialog: `opt_menu`, `opt_item_<1..6>`, `opt_lang_menu`, `opt_lang_<1..2>`, `sens_box_<1..3>`, `ng_onoff`, `ng_field`, `ng_get`, `ng_set`, `fw_text`, `sw_text`, `br_box`, `br_ok`, `br_cancel`, `ps_m<1..6>` (save and load share ids under their own baseline), `ps_export`, `ps_import`, `rst_current`, `rst_all`, `rst_cancel` (final ids after T006) |
| matrix ids | `route_panel`, `rt_hdr_1`, `rt_hdr_14`, `rt_row_1`, `rt_row_10`, `rt_cell_1_1`, `rt_cell_10_14`, `rt_rst`; `repeat.rt_col_pitch` 78, `repeat.rt_row_pitch` 34 |
| `route` | **new** `{in_bank: {high_level: "HL", low_level: "LL", optical: "LL"\|"HL", usb_audio: "LL"\|"HL"}, rst: "inactive" \| "rows"}` from T006 |
| `fidelity.baselines` | **new** entries `route, option_menu, language, sensitivity, noise_gate, fw_version, sw_version, bridge, save, load, eq_reset` → reference file names |
| `fidelity.regions` | **new** map baseline → `{<region>: [x, y, w, h]}` for `visualdiff`; default = the main-window regions |
| `deliberate_differences` | entries are keyed by element id, each with a reason: `rt_rst` (D4), `opt_lang_menu`/`opt_lang_1`/`opt_lang_2` (language sub-menu opens left), `dlg_fw_version` (D7), `dlg_sw_version` (D6); the disabled Factory Reset / Ukrainian entries (D5) are not listed because they match the original |

### LayoutDump (unchanged format)
Dialog and matrix elements are dumped while open; `values` includes `rt_cell_<r>_<c>` texts,
`ng_field`, `fw_text`, `sw_text`, the highlighted preset (`ps_active`), `sens_active`,
`br_box` ("on"/"off").

## Harness records — additions

Expectation kinds in `<scenario>.expect.json`:
- `builder_packets` helpers **new**: `{"helper": "routing_rmw", "args": [ch, {name: pct}]}`,
  `{"helper": "bridge_set", "args": [on]}` (= `[build_link_reset(), build_bridge(on)]`),
  `{"helper": "preset_recall_seq", "args": [slot]}` (= `[build_preset_recall(slot),
  build_link_reset()]`), `{"helper": "dat_import", "args": ["<run-relative file>"]}`.
- `dump_values` **new**: `{"dump": "dump-<name>.json", "values": {"<id>": "<text>"}}`.
- Every file keeps the channel-0 guards (`absent_addr` CMD 0x0a @ 0x00b7; CMD 0x05 @ 0x00b7
  selector 0x01 = also the factory-reset guard).

`RouteMap` (**new**, output of `app/vm/routemap.py` for T006, local file `route-map.json`):
`{in_bank: {high_level, low_level, optical, usb_audio}: "HL"|"LL"|null, rst: {dialog: bool,
packets: [hex]}, eq_rst_dialog: bool}`.
