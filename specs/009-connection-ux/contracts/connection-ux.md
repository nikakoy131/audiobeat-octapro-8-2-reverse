# Contract: connection UI (feature 009)

Extends specs/007-app-bluetooth/contracts/link-ui.md. Everything not listed here is unchanged.
All tables below are implemented as pure functions in `app/tauri/src/connui.ts` and tested by
`app/tauri/tests/connui.test.ts`; the views only render their output.

## 1 Connection UI state

`connUi(s: MixerState) -> ConnUi`, first matching row wins:

| ConnUi | Condition |
|---|---|
| `blocked` | engine API mismatch (`s.conn_blocked`) |
| `connected` | `s.connection === "connected"` |
| `searching` | USB kind (`usb`/`hid`/`fake`), not user-stopped, and the last attempt ended in `DEVICE_NOT_FOUND` (`s.conn_error?.code === -32002`); also while a quiet attempt of this state is in flight |
| `connecting` | `s.connection === "connecting"` |
| `retrying` | disconnected, `s.reconnecting !== null`, not user-stopped |
| `idle` | everything else (never tried, user stopped, final error, Bluetooth without a saved amp) |

A quiet attempt (`searching`) never shows `Connecting...`: the Connection manager marks the
attempt `quiet` and the store keeps `searching` until a connect succeeds or fails with another
code.

## 2 Top button (`connect`, rectangle unchanged x 210 y 26 w 127 h 24)

`connectButton(s) -> {label, cls, title, action}`:

| ConnUi | Label | Class (colour) | Tooltip | Click action |
|---|---|---|---|---|
| `idle` | `Connect` | `disconnected` (`#791d1a`, original red) | `Connect to the amplifier` | `connect`: user_connect, attempt now with the retry policy of section 5; over Bluetooth without a saved amp: open the scan view instead |
| `searching` | `Connect` | `disconnected` | `No amp found. Looking for a USB amp every 2 s. Click to try now.` | `connect` (attempt now) |
| `connecting` | `Connecting...` | `connecting` (new colour `#8a6a12`, border `#b08a2a`; white text 5.1:1) | `Click to stop connecting` | `stop` |
| `retrying` | `Connecting (N)` (N = attempt number, 2..) | `connecting` | `Retrying, attempt N. Click to stop.` | `stop` |
| `connected` | `Connected` | `connected` (`#2b8772`, original green) | `Click to disconnect` | `disconnect` |
| `blocked` | `Connect` | `disconnected` + `disabled` (opacity 0.6) | `Engine version mismatch: reinstall the app` | none |

- `stop`: cancels the retry timer, marks the session user-stopped (no further retries), status
  `Stopped`. An in-flight `device.connect` cannot be cancelled in the engine: when it later
  succeeds, the manager calls `device.disconnect` at once and the UI stays `idle`; when it fails,
  nothing else happens.
- `disconnect`: unchanged 007 `userDisconnect()`; status `Disconnected`.
- Width: `Connecting (12)` is the longest label (15 characters, fits 127 px at 12 px).

## 3 Status box (`status`, rectangle unchanged x 1100 y 2 w 96 h 24)

Rule: at most 16 characters (research R7); the box's `title` holds the full sentence (section
6); raw codes, class names or engine messages are never shown. Engine `log` events of level
`error` and `fatal` events no longer go to the status box (they go to the app log, section 7);
the status shows `Engine error` / `Engine stopped` instead.

Error code table `statusFor(code, reason?)`. Rows 1-2 are feature 008's subset (its prefix);
if 008 lands with other words for them, this table wins and T009 aligns 008's strings.

| # | Code | Name | Status text | Retry after it |
|---|---|---|---|---|
| 1 | -32002 | DEVICE_NOT_FOUND | `No amp found` | USB: yes, quiet (`searching`); BLE: per section 5 |
| 2 | -32014 | USB_LIBRARY_MISSING (008) | `No USB library` | no (final) |
| 3 | -32011 | ADAPTER_OFF | `Bluetooth off`; `reason: "no_adapter"` -> `No BT adapter` | no (final) |
| 4 | -32012 | PERMISSION_DENIED | `BT not allowed` | no (final) |
| 5 | -32010 | BLE_UNAVAILABLE | `No BT support` | no (final) |
| 6 | -32001 | NOT_CONNECTED (and every lost link) | `Link lost` | yes (007 FR-029) |
| 7 | -32003 | TIMEOUT | `No reply` | yes |
| 8 | -32008 | BUSY | `Busy` | yes |
| 9 | -32006 | TRANSPORT_ERROR | `Connect failed` | yes |
| 10 | -32007 | UNSUPPORTED_TRANSPORT | `Not supported` | no (final) |
| 11 | -32005 | FORBIDDEN | `Not allowed` | no (final) |
| 12 | -32013 | CANCELLED | (unchanged, nothing shown) | - |
| 13 | any other / no code | - | `Connect failed` | yes |

Other status texts: `Connecting` is never shown (the button says it); `Reading n/10` (007);
`Stopped`; `Disconnected`; `Engine mismatch` (API mismatch); `Engine stopped` (engine exited and
not restarted); `Engine error` (a `fatal` event). 007's writer texts (`Not applied: ...`, `Amp
shows ...`, `N changes discarded ...`) are unchanged; they may exceed 16 characters, so the
tooltip always carries the full text (non-goal: rewording them).

## 4 Device combo (`device`, head rectangle unchanged x 345 y 26 w 97 h 24)

`deviceMenu(s) -> {head, items: [{value, label, disabled?, title?, action?}]}`.

Head text:

| Situation | Head |
|---|---|
| Bluetooth transport (`ble`/`ble-sim`), device known (connected or saved) | `BT ` + short name (below), e.g. `BT OctaPro`; `BT` when the name is empty or longer than 10 characters after shortening |
| Bluetooth transport, no device yet | `BT` |
| USB kind, `usb_devices.count >= 1` | `USB<k+1>` of the chosen index (as today) |
| USB kind, `usb_devices.count === 0` | `No USB` |
| USB kind, `usb_devices.error === "missing"` (code -32014) | `No USB` |
| USB kind, count unknown (`null`: before the first list or connect answer) | `USB` |

Short name: strip a leading `AB ` and a trailing ` BLE` (`AB OctaPro BLE` -> `OctaPro`).

Items, in this order:

1. USB: `USB1`..`USBn` for n = `usb_devices.count` >= 1; else one disabled entry
   `USB (none found)` (title `No USB amplifier found. Plug it in and switch it on.`), or
   `USB (library missing)` (title = the -32014 sentence) when the library is missing; when the
   count is unknown: one enabled entry `USB` (picking it tries to connect).
2. Bluetooth device: only when a Bluetooth device is connected or saved: `BT <short name>`
   (value `ble:saved`).
3. `Bluetooth...` (value `ble:pick`, an action item).

Picking:

| Pick | Effect |
|---|---|
| `usb:<k>` while connected to the same USB index | nothing |
| `usb:<k>` otherwise | `connectTo({transport: kind("usb"), device_index: k})` (disconnects first when connected); on success `settings.set {transport: "usb"}` |
| `ble:saved` while connected to it | nothing |
| `ble:saved` otherwise | `connectTo({transport: kind("ble"), address: saved})`; on success settings as 007 |
| `ble:pick` | open the Connection dialog on the scan view (section 6, `auto_scan: true`) |
| disabled entry | nothing (list stays open, like disabled menu items) |

- The combo is disabled while `connUi === "connecting"` (a connect is in flight).
- Opening the list refreshes the USB count with `device.list {transport: kind("usb")}` (engine
  local, section 8); the list is redrawn when the answer arrives. The count is also refreshed on
  start and after every disconnect, and set to 0 by a USB attempt that ends in DEVICE_NOT_FOUND, and to the connect result's
  `device_count` on a USB success.
- Keyboard on the closed combo (Up/Down picks the neighbour at once, 004): disabled entries and
  the `Bluetooth...` action are skipped; Enter on an open list picks as a click does.
- List width: `max(head width, 150 px)` so `USB (library missing)` fits (deliberate difference
  `device`).

## 5 Retry and start-up policy

| Case | Policy |
|---|---|
| Start, transport from env `OCTAPRO_TRANSPORT` (any kind) | auto-connect, unbounded retry (007 behaviour; developer and VM use) |
| Start, USB kind from settings or default (first run) | auto-connect; retry every 2 s; a DEVICE_NOT_FOUND result is quiet (`searching`) |
| Start, `ble` from settings with a saved address | auto-connect, visible (`Connecting...`), at most 3 attempts (delays 1 s, 2 s), then `idle` with the last error's status |
| Start, `ble` from settings without a saved address | no attempt; `idle`; status empty; the button's `connect` opens the scan view |
| User `connect` (button), USB | as start USB (quiet unbounded retry on DEVICE_NOT_FOUND) |
| User `connect` (button), Bluetooth with a saved amp | at most 3 attempts, then `idle` |
| Lost link (any transport) | 007 FR-029 unchanged: immediate first retry, then backoff, unbounded |
| Final codes (section 3 column "no") on any attempt | stop retrying at once; `idle`; status from the table |
| Dialog / combo `connectTo` | one attempt, no retry; errors go back to the caller (007) |

`app_config` gains `transport_source: "env" | "settings" | "default"` (Rust shell) so the app
can tell the env override from a saved choice, and `ble_kind: "ble" | "ble-sim"` (from
`OCTAPRO_BLE_KIND`, default `ble`; `ble-sim` when `OCTAPRO_TRANSPORT=ble-sim`) so the VM can
start on USB and still scan the simulator.

## 6 Connection dialog, scan view

Rectangle and existing children unchanged (007). Additions (layout.json):

| Id | Rect | What |
|---|---|---|
| `conn_show_all` | x 592 y 250 w 14 h 14 | tick box, label `Show all` at x 614 (dialog text style) |
| `conn_help` | x 416 y 282 w 368 h 142 | multi-line help text over the row area, shown only when no row is shown and there is help to show; 12 px, line height 18 px, `dialog_text` colour, wraps |

Opening:

- From Option > `Connection...`: as 007 (current transport ticked, no scan).
- From the combo's `Bluetooth...` or the top button over Bluetooth without a saved amp: dialog
  opens with Bluetooth ticked and starts a scan at once (`auto_scan`), unless connected over
  Bluetooth (then no scan: message `Connected to <name>. Disconnect to scan again.`).

Scan states `scanView(dialog, platform, now)` -> `{rows, help, message, scanLabel}`:

| State | Scan button | conn_help | conn_msg |
|---|---|---|---|
| not scanned yet (Bluetooth ticked) | `Scan` | `Press Scan to look for the amplifier.` | empty |
| scanning, t < seconds + 3 s | `Scanning...` (disabled) | `Scanning for Bluetooth devices... <t> s` (whole seconds, updated once a second, no animation) | empty |
| scanning, t >= seconds + 3 s, macOS | `Scanning...` | `Waiting for Bluetooth permission. If macOS asks whether OctaPro may use Bluetooth, choose Allow.` | empty |
| scanning, t >= seconds + 3 s, other OS | `Scanning...` | `The scan is taking longer than expected...` | empty |
| results with >= 1 OctaPro | `Scan` | hidden (rows shown) | `Found 1 amplifier` / `Found N amplifiers`, plus `, M other devices nearby` when M > 0 (`1 other device`) |
| only other devices, Show all off | `Scan` | `No OctaPro found. Is the amp powered and in range? Tick Show all to list the other devices.` | `No OctaPro found, M other devices nearby` |
| only other devices, Show all on | `Scan` | hidden (rows shown) | `No OctaPro found, M other devices nearby` |
| no devices at all | `Scan` | `No Bluetooth devices found. Is the amp powered and in range?` | `No devices found` |
| error | `Scan` | the help text of the error (below) | the error sentence (007 table, amended below) |
| connecting | Connect button `Connecting...` (disabled) | unchanged | `Connecting to <name>...` |
| connected | `Scan` | unchanged | `Connected to <name>` |

Rows (`conn_row_1..6`). Owner field report 2026-12-15 (macOS, no amp in range): six rows, one
named (a pair of headphones), five showing only `-53 dBm`, `-54 dBm` ... (unnamed advertisers:
phones, trackers, earbuds), message `No amplifier found`. Rules, all in
`connui.ts` `scanRows(devices, showAll, saved)` and tested row by row:

- **Dedupe** by address (engine and app both): one row per address, the strongest rssi and the
  first non-empty name win.
- **Classes**: OctaPro (`is_octapro`) -> class `amp` (bold name, always listed); named
  non-OctaPro and unnamed devices -> class `other` (55 % opacity), listed only with Show all on.
  Unnamed devices are therefore never shown by default.
- **Label**: `<name>`; an empty or missing name -> `Unnamed device <XXXX>` where `XXXX` is the
  last four hex digits of the address in upper case (stable per device; works for MAC
  addresses and macOS CoreBluetooth UUIDs; four digits identify nothing outside the room). The
  full address stays out of the UI (tooltip: 007 shortened form).
- Right part: `<bars> <rssi> dBm` (bars: the 007 link bars glyph, 3 for rssi >= -60, 2 for
  -75..-61, 1 for -90..-76, 0 below or unknown; `- dBm` when unknown); plus `  last used` for
  the saved address.
- **Order** (stable): OctaPro rows first, then named others, then unnamed; inside each group
  by rssi, strongest first; ties by address. The list changes only when a scan answer arrives
  (no live updates, nothing moves under the pointer; hover only highlights).
- **Selection** is kept by address across a rescan and across Show all toggles; if the
  selected device is gone, pre-select per the next rule. Pre-selection after a scan: the saved
  address if listed, else the first OctaPro row, else none (never an `other` row).
- **Cap and scroll**: at most 30 devices are kept (after dedupe, in order); 6 rows are visible;
  the mouse wheel over the rows and the Up/Down keys scroll (the selection follows the keys and
  stays visible); when there are more than 6 the message line ends with ` (1-6 of N)` showing
  the visible range.
- Connect with no row selected and no saved amp: message `Select an amplifier first.`.

Counters line (`conn_stats`): empty while this app session has never been connected (no
`event.link` received yet); the 007 text `No link statistics yet` is dropped.

Error sentences (conn_msg) and help (conn_help); `platform` from `engine.hello`:

| Code / reason | conn_msg | conn_help: macOS | conn_help: Linux | conn_help: Windows |
|---|---|---|---|---|
| -32012, reason `denied` or `unknown` | `Bluetooth access is not allowed.` | `Open System Settings > Privacy & Security > Bluetooth and turn on OctaPro. Then press Scan again; if it still fails, quit and reopen OctaPro.` | `BlueZ refused access. Check that bluetoothd is running (systemctl status bluetooth) and that your user may use Bluetooth (bluetooth group or polkit rules).` | `Open Settings > Privacy & security > Radios and allow apps to control device radios. Then press Scan again.` |
| -32012, reason `restricted` | `Bluetooth access is restricted.` | `Bluetooth is restricted on this Mac (for example by a management profile or Screen Time). Ask the administrator to allow it.` | as `denied` | as `denied` |
| -32011, reason `powered_off` or none | `Bluetooth is off.` | `Turn Bluetooth on in Control Center or System Settings > Bluetooth, then press Scan.` | `Turn Bluetooth on (bluetoothctl power on, or your desktop's Bluetooth switch) and check that bluetoothd is running (systemctl status bluetooth).` | `Turn Bluetooth on in Settings > Bluetooth & devices, then press Scan.` |
| -32011, reason `no_adapter` / `no_central` | `No Bluetooth adapter found.` | `This Mac reports no Bluetooth hardware.` | `No Bluetooth adapter found. Plug in a Bluetooth LE adapter and check that bluetoothd is running (systemctl status bluetooth).` | `No Bluetooth LE adapter found. Check Device Manager > Bluetooth.` |
| -32010 | `Bluetooth support is not available in this build.` | same text + `Use USB instead.` | same | same |
| -32002 (connect) | `Amplifier not found. Is it switched on and in range?` | - | - | - |
| -32003 | `The amplifier did not answer in time.` | - | - | - |
| -32008 | `Disconnect first, then scan again.` | - | - | - |
| other | `Connection failed.` | - | - | - |

The message line's tooltip is `<NAME> (<code>): <data.detail>` of the last error, so the raw
detail is one hover away and in the copied log, never in the visible text.

## 7 App connection log

The app keeps the last 50 connection events (`time`, transport kind, code name, `data.detail`;
addresses already shortened by the engine) in memory. `Copy log` puts them first, as
`app <ISO time> <kind> <NAME>: <detail>` lines, then 007's engine summary and link log. Engine
`log` (error) and `fatal` events are added there too.

## 8 Layout dump additions (VM checks)

- `connect`: value = label (as today) plus `state` = ConnUi.
- `device`: value = head text plus `items` = the item labels and `disabled` flags.
- `status`: value plus `title`.
- `conn_help`: value (text) and visibility; `conn_row_n`: classes `amp`/`other`/`sel`.
