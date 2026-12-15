# Implementation Plan: Connection UX (feature 009)

**Branch**: `009-connection-ux` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

## Summary

Make the connection state honest and Bluetooth reachable without changing the window's look:
one pure module (`app/tauri/src/connui.ts`) owns every table (UI state, button label/colour/
action, status text per error code, device combo head/items, scan view), the views render it,
and the connection manager gets an explicit retry policy (quiet USB search, final errors,
bounded Bluetooth start-up, stop while connecting). The engine gains a USB count without
connecting (`device.list`), a correct Bluetooth error mapping by bleak's `reason` (fixes denied
permission shown as "off"), and a scan simulation for the VM. The Rust shell reports where the
transport came from. Proven by vitest tables, pytest, cargo test and eight VM scenarios with
screenshots.

## Technical Context

**Language/Version**: TypeScript (web UI, vitest + happy-dom), Python 3.15 (engine), Rust stable
(shell `app_config`), bash (VM scenarios).

**Primary Dependencies**: none new (bleak 3.1 already in the engine; 008 adds `libusb-package`).

**Testing**: vitest, pytest (stub bleak exceptions with `reason`, virtual clock for
`prompt_ms`), `cargo test --workspace`, VM scenarios (`app/vm/run-all.sh`).

**Constraints**: constitution (public repo, emulated hardware only, VM run with screenshots
before merge, documentation BLE addresses only); layout version stays 3; engine api stays 2
(additive).

## Constitution Check

| Principle | How this plan complies |
|---|---|
| I Public repo | only simulated documentation addresses (`00:00:5E:00:53:xx`); no vendor screenshots committed (reference stays local) |
| II Wording | neutral wording |
| III Quality gate | Python gate and `app/vm/check.sh` per task; new behaviour has tests |
| IV Evidence | no protocol claims; the macOS permission findings cite bleak source and are marked unverified |
| V Safe by default | no new packets; `device.list` only enumerates |
| VI Emulated only | VM + ble-sim + fake; no hardware; unverified list in spec |
| VII Delivery | PR, CI green, VM run with screenshots; no tag |

No violations.

## Design

### Pure tables: `app/tauri/src/connui.ts` (new)

- `connUi(s)`, `connectButton(s)`, `statusFor(code, reason)`, `STATUS_MAX = 16`,
  `isFinal(code)`, `deviceMenu(s)`, `scanRows(devices, showAll, saved)` (dedupe, labels,
  classes, stable order, 30 cap), `scanSummary(rows, hidden, offset)`, `connStatsText` (empty
  before a first connect), `shortBtName(name)`, `scanView(d, platform, now)`,
  `errorSentence(e)` and `errorHelp(e, platform)` (moved from `views/dialogs/connection.ts`,
  which re-exports `errorSentence` for existing imports), `signalBars(rssi)`.
- All strings of contracts/connection-ux.md live here, nowhere else.

### State (`types.ts`, `store.ts`)

New `MixerState` fields: `conn_error: {code, name, reason, detail, at} | null` (last connect /
scan error), `conn_quiet: boolean` (current attempt is a quiet USB search), `conn_blocked:
boolean`, `usb_devices: {count: number | null, missing: boolean}`, `ble_device: {name, address}
| null` (saved or connected), `platform: string | null`, `conn_log: ConnLogLine[]` (max 50).
New actions: `conn_error`, `conn_quiet`, `conn_blocked`, `usb_devices`, `ble_device`,
`platform`, `conn_log`. `open_dialog` gains optional `auto_scan` for kind `connection`;
`ConnectionDialog` gains `show_all: boolean`, `scan_started: number | null` (epoch ms),
`auto_scan: boolean`, `error: {code, name, reason, detail} | null`.

### Connection manager (`connection.ts`)

- `ConnectTarget` gains `device_index?`.
- `startPolicy(source, kind, savedAddress)` returns `{auto: boolean, maxAttempts: number |
  null}` per connection-ux.md section 5; `main.ts` calls `conn.start(policy)` instead of
  `attempt()`.
- On a failed attempt: dispatch `conn_error` (code, name, `data.reason`, `data.detail`), the
  short status (`statusFor`), append `conn_log`; final codes (`isFinal`) -> no schedule;
  USB kind + DEVICE_NOT_FOUND -> next attempt quiet (`conn_quiet: true`, no `connecting`
  dispatch for quiet attempts, `usb_devices.count = 0`); attempt limit reached -> idle.
- `stop()`: cancel timer, `user_disconnect`, status `Stopped`, remember `cancelPending = true`
  so an in-flight connect that resolves calls `device.disconnect` and dispatches disconnected.
- `userToggle()` becomes `userAction(action)` driven by `connectButton(s).action`.
- `lost()` unchanged (007 FR-029). `onEvent`: `log` errors and `fatal` -> `conn_log` + status
  `Engine error`; `hello` -> `platform`; API mismatch -> `conn_blocked` + `Engine mismatch`.
- `refreshUsb()`: `device.list {transport: kind("usb")}` -> `usb_devices` (METHOD_NOT_FOUND ->
  unknown; -32014 -> missing).

### Views

- `views/topbar.ts`: render `connectButton` (label, class `connected|connecting|disconnected`,
  `disabled`, `title`), `status` with `title`, `deviceMenu` into the Dropdown; picks call
  `ctx.pickDevice(value)`.
- `views/dropdown.ts`: `DropdownItem.disabled?`, `title?`, `action?` (skipped by closed-combo
  arrows); `onOpen` hook; list `min-width: 150px` option (`minListW`).
- `views/dialogs/connection.ts`: `show_all` tick box + label, `conn_help`, rows with classes
  `amp`/`other`, bars glyph (`views/assets.ts` link bars reused), auto scan on open, elapsed
  ticker (1 s interval while scanning, cleared in `destroy`), late-answer drop (scan id), message
  tooltip, `Copy log` prefix from `conn_log`.
- `views/ctx.ts`: `Ctx.pickDevice(value)`, `ConnApi.connectTo` target with `device_index`,
  `ConnApi.platform()`.
- `main.ts`: read `transport_source` / `ble_kind` / `ble` from `appConfig()`, compute the start
  policy, `refreshUsb()` on start, wire `pickDevice`; `kind("ble")` returns `ble_kind`.
- `theme.css`: `[data-layout=connect].connecting`, `.disabled`; `.conn-row.amp`,
  `.conn-row.other`; `.conn-help`; `.dd-item.disabled`; dropdown list min width.
- `layout-dump.ts`: section 8 fields.

### Shell (Rust)

`app/tauri/src-tauri/src/main.rs` `config_json(settings, env_transport, env_ble_kind)`: adds
`transport_source` (`env` when `OCTAPRO_TRANSPORT` is set, `settings` when the engine's
`settings.get` has a transport, else `default`) and `ble_kind` (`OCTAPRO_BLE_KIND` if `ble` or
`ble-sim`, else `ble-sim` when the transport is `ble-sim`, else `ble`). Unit tests next to it.

### Engine (Python)

- `src/octapro/errors.py`: `AdapterOff` / `PermissionDenied` take `reason: str | None`.
- `src/octapro/transport/ble.py` `map_bleak_error`: reason-first mapping, heuristics fallback
  with reasons.
- `src/octapro/engine/methods.py`: `map_exception` copies `reason` into `data`; `device.list`
  (engine-local; added to the local-method set and the method table); ble-sim scan/connect
  modes via a parsed `BleSimScan` setting (constructor argument, from `engine/__main__`/entry
  args and env); `prompt_ms` sleeps on the engine clock in the scan thread.
- `src/octapro/transport/linksim.py`: `SIM_SCAN_OTHERS` list and `BleSimScan.parse()`.
- `src/octapro/engine/__main__.py` (or wherever `--link-sim` is parsed): `--ble-sim-scan`.
- Goldens: `tests/golden/engine/hello_connect_read.jsonl` methods list.

### VM harness

- `app/vm/scenarios/mixer-common.sh`: `launch_app` passes `OCTAPRO_BLE_SIM_SCAN` and
  `OCTAPRO_BLE_KIND`; `WAIT_GREEN=0` path already exists; new helper `wait_value <id> <regex>
  <s>`.
- Eight scenarios + `.expect.json` (table below); added to `app/vm/run-all.sh`.
- Existing expectations updated: `dialog-connection` (message `Found 2 amplifiers, 1 other device
  nearby`, Show all step), `dialog-connection-noadapter` (new sentences), any check of
  the label `Disconnect`.

| Scenario | Setup | Steps (screenshots) | Checks (dump) |
|---|---|---|---|
| `conn-disconnected-no-usb` | `OCTAPRO_TRANSPORT=hid`, `WAIT_GREEN=0`, shim stopped before launch | start; wait 6 s; open combo | `connect` = `Connect` (state `searching`) in every dump for 6 s; `status` = `No amp found`; `device` = `No USB`; items `USB (none found)` (disabled), `Bluetooth...` |
| `conn-usb-found` | hid, shim running | start (green); open combo; click button (disconnect); click again | `Connected`; `device` `USB1`; items `USB1`, `Bluetooth...`; after click `Connect` + `Disconnected`; then `Connected` |
| `conn-ble-scan-list` | hid, shim stopped, `OCTAPRO_BLE_KIND=ble-sim` | combo > `Bluetooth...` (dialog opens scanning); results; tick Show all | `Scanning...` seen; `conn_msg` `Found 2 amplifiers, 1 other device nearby`; rows 1-2 class `amp`; after Show all row 3 `Other device` class `other` |
| `conn-ble-scan-empty` | as above + `OCTAPRO_BLE_SIM_SCAN=empty` | combo > `Bluetooth...` | `conn_help` = `No Bluetooth devices found. Is the amp powered and in range?` |
| `conn-ble-adapter-off` | + `OCTAPRO_BLE_SIM_SCAN=adapter_off` | combo > `Bluetooth...` | `conn_msg` `Bluetooth is off.`; `conn_help` = Linux off help |
| `conn-ble-permission-denied` | + `OCTAPRO_BLE_SIM_SCAN=permission_denied,prompt_ms=12000` | combo > `Bluetooth...`; screenshot at ~10 s (waiting text); then the denial | `conn_help` `The scan is taking longer than expected...` (Linux guest) then the Linux denied help; `conn_msg` `Bluetooth access is not allowed.` |
| `conn-ble-scan-crowded` | as `conn-ble-scan-list` + `OCTAPRO_BLE_SIM_SCAN=crowded` (owner report R8b) | combo > `Bluetooth...`; results; tick Show all; select row 3; wheel down over the rows; Scan again | before Show all: one row (`AB OctaPro BLE`, `amp`, selected), `conn_msg` `Found 1 amplifier, 9 other devices nearby`, `conn_stats` empty; after: rows OctaPro, `Headphones`, `Unnamed device 5320`... (no duplicate address), message ends `(1-6 of 10)`; after scrolling the range changes; after the rescan row order identical and the selection still on the same device |
| `conn-connect-from-combo` | hid, shim stopped, `OCTAPRO_BLE_KIND=ble-sim` | combo > `Bluetooth...`; Connect (row 1 pre-selected); Escape; open combo; close app; relaunch with `OCTAPRO_TRANSPORT` unset | `Connected to AB OctaPro BLE`; `connect` `Connected`; `device` `BT OctaPro`; items include `BT OctaPro`, `USB (none found)`, `Bluetooth...`; after relaunch: `Connecting...` then `Connected` over ble-sim with `BT OctaPro` (saved transport, bounded policy); guest config holds the documentation address only |

Note for `conn-connect-from-combo`: the relaunch must not set `OCTAPRO_TRANSPORT` (else the env
policy applies); `launch_app` gets `OCTAPRO_TRANSPORT=` support (empty = unset) for that step.

## Files touched (for the rebase on 008)

New: `app/tauri/src/connui.ts`, `app/tauri/tests/connui.test.ts`,
`app/vm/scenarios/conn-*.sh` + `.expect.json` (8 pairs), `specs/009-connection-ux/*`.

Changed:
- TS: `app/tauri/src/{connection,store,types,main,layout-dump,theme.css}.ts|css`,
  `app/tauri/src/views/{topbar,dropdown,ctx,assets}.ts`,
  `app/tauri/src/views/dialogs/connection.ts`; tests `app/tauri/tests/{topbar,dropdown,
  connection,connection-dialog,store,layout}.test.ts`.
- Rust: `app/tauri/src-tauri/src/main.rs`.
- Python: `src/octapro/errors.py`, `src/octapro/transport/{ble,linksim}.py`,
  `src/octapro/engine/methods.py`, the engine arg parser (`src/octapro/engine/__main__.py` /
  `server.py`, whichever parses `--link-sim`); tests `tests/test_ble_transport.py`,
  `tests/test_engine_methods.py` (or new `tests/test_engine_connection_ux.py`),
  `tests/test_linksim.py`, `tests/test_layout_json.py`, `tests/golden/engine/*.jsonl`.
- Shared: `app/shared/layout.json`.
- VM: `app/vm/scenarios/{mixer-common.sh,dialog-connection.sh,dialog-connection.expect.json,
  dialog-connection-noadapter.expect.json}`, `app/vm/run-all.sh`.
- Docs: `app/README.md`, `specs/007-app-bluetooth/contracts/link-ui.md` (superseded note),
  `CLAUDE.md` (project layout line for `connui.ts`).

Expected conflicts with 008: `src/octapro/engine/methods.py` (`map_exception`, imports),
`src/octapro/engine/rpc.py` (none if 009 only uses -32014), `app/tauri/src/connection.ts`
(error text), version files (R9), `tests/golden/engine/hello_connect_read.jsonl` (hello gains
`usb` in 008 and `device.list` in 009: keep both).

## Merge with 008

1. If 008 is merged: `git rebase origin/master`, resolve the files above (keep 008's
   `USB_LIBRARY_MISSING` and `hello.usb`; keep 009's tables, which already include -32014).
2. If 008 is not merged when 009 is ready: wait for it (009's row 2 and the `missing` combo
   state need -32014); until then `statusFor(-32014)` is tested against the constant only.
3. Version per research R9.
