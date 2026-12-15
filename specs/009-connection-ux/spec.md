# Feature 009: Connection UX

Status: merged (PR #26), released in app-v0.2.2-alpha.1. Amended 2026-12-15 with the owner's macOS field report (research R8b). Branch `009-connection-ux` (from master 6a77709). Depends on feature 008
(`USB_LIBRARY_MISSING` -32014, bundled libusb); rebase on it before merge (plan.md "Merge with
008").

## Problem

The owner ran the released macOS app without an amp attached, only to try Bluetooth scanning,
and reported: (1) "USB shows wrong state": the red button labelled `Disconnect` next to a fixed
`USB1` combo reads as if the app were connected or a USB amp were present, and the status box
showed clipped raw error text; (2) "Bluetooth connection functionality is not visible and
usable": it hides in Option menu item 7 `Connection...`, and the dialog needs Bluetooth ticked
and Scan pressed before anything happens. Analysis also found that a denied macOS Bluetooth
permission is reported as "Bluetooth is off" (research R4.5), so a user without permission is
told the wrong thing. Decisions D1-D5, evidence and the current code paths are in
[research.md](./research.md); the exact UI tables in
[contracts/connection-ux.md](./contracts/connection-ux.md); the engine delta in
[contracts/engine-api.md](./contracts/engine-api.md).

## User stories

- **US1 Honest state (P1).** With no amp attached I see a red `Connect` button, `No USB` in the
  device box and `No amp found` in the status box; nothing suggests I am connected. When I plug
  the amp in, the app connects by itself and the button turns green `Connected`.
- **US2 Bluetooth is one click away (P1).** I open the device box, choose `Bluetooth...`, and the
  Connection dialog opens already scanning. The amp appears first and highlighted with its
  signal; I press Connect, the mixer fills in, and the device box says `BT OctaPro`.
- **US3 The scan explains itself (P1).** If nothing is found, Bluetooth is off, or the OS denies
  access, the dialog says so in plain words with the exact steps for my OS (macOS System
  Settings path, Linux bluetoothd, Windows radio), and on macOS it tells me to answer the
  permission prompt while it waits.
- **US4 I stay in control (P2).** While the app is connecting or retrying, the button says so
  (`Connecting...`, `Connecting (3)`) and one click stops it; one click on `Connected`
  disconnects. Errors are short in the status box, and the full detail is in the tooltip and in
  the copied log.
- **US5 Last choice remembered, no surprises (P2).** Next start the app uses the transport I last
  connected with: USB keeps looking quietly; a saved Bluetooth amp is tried a few times visibly
  and then the app stops; a first run never starts Bluetooth on its own.

## Functional requirements

### Top button (D1)

- **FR-001 States.** The `connect` button renders the state table of connection-ux.md section 2:
  `idle` and `searching` -> red `Connect`; `connecting` -> amber `Connecting...`; `retrying` ->
  amber `Connecting (N)`; `connected` -> green `Connected`; `blocked` -> disabled red `Connect`.
  State derivation per section 1. Each state has the listed tooltip.
- **FR-002 Click.** `idle`/`searching`: connect now (Bluetooth without a saved amp: opens the
  scan view, FR-012). `connecting`/`retrying`: stop (no more retries, status `Stopped`; an
  in-flight connect that succeeds later is disconnected at once). `connected`: disconnect
  (status `Disconnected`). `blocked`: nothing.
- **FR-003 No flicker.** Quiet USB search attempts (after DEVICE_NOT_FOUND) never show
  `Connecting...`; the button changes only when an amp is found or a different error occurs.
- **FR-004 Colour.** New layout colour `connecting` `#8a6a12` (border `#b08a2a`), white label;
  contrast >= 4.5:1 tested from layout.json. Red and green stay the original's colours.

### Status text (D3)

- **FR-005 Error table.** Every connect/scan error is shown in the `status` box as the short text
  of connection-ux.md section 3 (at most 16 characters, tested), never a raw code, class name or
  engine message. Rows 1-2 (DEVICE_NOT_FOUND `No amp found`, USB_LIBRARY_MISSING `No USB
  library`) are feature 008's subset and the table's prefix.
- **FR-006 Details.** The status box's tooltip is the full sentence; engine `log` (error) and
  `fatal` events no longer overwrite the status box (status `Engine error` instead), and go to the
  app connection log (FR-019).
- **FR-007 Final errors.** USB_LIBRARY_MISSING, ADAPTER_OFF, PERMISSION_DENIED, BLE_UNAVAILABLE,
  UNSUPPORTED_TRANSPORT and FORBIDDEN stop automatic retries at once (state `idle`); all other
  errors keep the retry policy of FR-010.

### Device combo (D2)

- **FR-008 Head.** The `device` head text follows connection-ux.md section 4: `USB<k>` only when
  that many USB amps are known to exist, `No USB` when none (or no USB library), `USB` while
  unknown, `BT <short name>` / `BT` over Bluetooth.
- **FR-009 Items and picking.** Items: the USB amps found (`USB1..n`) or one disabled `USB (none
  found)` / `USB (library missing)` entry, the saved/connected Bluetooth amp (`BT OctaPro`), and
  `Bluetooth...`. Picking a USB entry or the saved Bluetooth amp connects to it (one attempt via
  `connectTo`, disconnecting first; on success the transport is saved); `Bluetooth...` opens the
  scan view (FR-012). Disabled entries do nothing; the closed-combo arrow keys skip disabled and
  action entries; the combo is disabled while a connect is in flight. The list is at least 150 px
  wide.
- **FR-010 USB count without connecting.** New engine-local method `device.list {transport}` ->
  `{count}` (contracts/engine-api.md); the app calls it on start, each time the combo opens, and
  after a disconnect; a USB attempt ending in DEVICE_NOT_FOUND sets the count to 0, a USB success
  to the connect result's `device_count`. An engine without the method leaves the count unknown.
- **FR-011 Start-up and retry policy.** connection-ux.md section 5: USB (also first run) =
  auto-connect, quiet retry every 2 s while no amp is found, status `No amp found`; Bluetooth
  saved with an address = visible auto-connect, at most 3 attempts, then `idle`; Bluetooth
  without an address = no attempt; `OCTAPRO_TRANSPORT` env = 007 behaviour (unbounded). Lost
  links keep 007 FR-029. The transport is saved only after a successful connect (as 007). The
  shell's `app_config` adds `transport_source` and `ble_kind` (`OCTAPRO_BLE_KIND`).

### Bluetooth scan view (D2, D4)

- **FR-012 Direct entry.** Choosing `Bluetooth...` (combo) or pressing `Connect` over Bluetooth
  without a saved amp opens the Connection dialog with Bluetooth ticked and a scan started at
  once; when already connected over Bluetooth it does not scan and says `Connected to <name>.
  Disconnect to scan again.`. Option > `Connection...` stays (007 behaviour, no auto scan).
- **FR-013 Rows.** OctaPro devices first, bold (class `amp`), with name, signal bars and dBm, and
  `last used` for the saved amp; pre-selected: the saved amp, else the first OctaPro (never
  another device).
- **FR-014 Show all.** New tick box `conn_show_all` `Show all`, unticked on every dialog open.
  Off: only OctaPro rows are listed and the message counts the hidden others. On: other devices
  follow, dimmed (class `other`), selectable; Connect to one is allowed and fails with the normal
  sentence if it is not an amp. Unnamed devices count as other devices (hidden by default).
- **FR-015 Scan states.** The help area `conn_help` (over the row area, shown only when no rows
  are shown) and the message line follow connection-ux.md section 6: not scanned, scanning with
  elapsed seconds (no animation), results (`Found N amplifiers`), only others, nothing found
  (`No Bluetooth devices found. Is the amp powered and in range?`), connecting, connected,
  errors.
- **FR-016 Permission wait.** While a scan has run for more than its duration + 3 s without an
  answer, the help reads, on macOS, `Waiting for Bluetooth permission. If macOS asks whether
  OctaPro may use Bluetooth, choose Allow.` and elsewhere `The scan is taking longer than
  expected...`. The app stays responsive; closing the dialog drops the late answer.
- **FR-017 OS steps.** ADAPTER_OFF, PERMISSION_DENIED (reasons denied/restricted/unknown) and
  BLE_UNAVAILABLE show the per-OS help of connection-ux.md section 6 (`platform` from
  `engine.hello`: `darwin`, `linux`, `win32`).
- **FR-018 Connect action.** The Connect button connects to the selected row (or the saved amp);
  while busy it reads `Connecting...` and is disabled; on success the dialog stays open showing
  `Connected to <name>`, the app is on Bluetooth and the combo head shows `BT <short name>`.
- **FR-019 App connection log.** The app keeps the last 50 connection errors and engine error
  events (time, kind, code name, detail); `Copy log` puts them before 007's summary and link log.
  The message line's tooltip shows `<NAME> (<code>): <detail>` of the last error.

- **FR-025 Crowded scan lists (owner field report, research R8b).** Per connection-ux.md section
  6: dedupe by address; unnamed devices labelled `Unnamed device <XXXX>` (last four hex digits of
  the address); stable order (OctaPro, named others, unnamed; then signal; ties by address), the
  list changes only when a scan answer arrives; the selection is kept by address across rescans
  and Show all toggles; at most 30 devices kept, six rows visible, mouse wheel and Up/Down scroll,
  ` (1-6 of N)` in the message line; the summary when no amp is listed reads `No OctaPro found,
  N other devices nearby`.
- **FR-026 Counters line.** `conn_stats` is empty until this app session has received its first
  `event.link` (the 007 text `No link statistics yet` is dropped).

### Engine (Python)

- **FR-020 Bluetooth error mapping.** `map_bleak_error` maps `BleakBluetoothNotAvailableError`
  by its `reason` first (contracts/engine-api.md table) and sets `data.reason`; a denied
  permission is no longer reported as ADAPTER_OFF. Word heuristics remain the fallback.
- **FR-021 Scan simulation.** `OCTAPRO_BLE_SIM_SCAN=<mode>[,prompt_ms=N]` makes `ble-sim` scans
  and connects return the modes of contracts/engine-api.md (list, others, empty, adapter_off,
  no_adapter, permission_denied, restricted, unavailable), optionally after a delay; refused
  values exit the engine with code 2.
- **FR-021a Scan dedupe.** `sort_scan` dedupes by address (strongest rssi, first non-empty name)
  and sorts stably (OctaPro, rssi, address); ble-sim mode `crowded` (named, unnamed and duplicate
  entries).
- **FR-022 `device.list`.** As FR-010; engine-local, enumeration only; listed in `engine.hello`.

### Layout, records, docs

- **FR-023 Layout.** `app/shared/layout.json` (version stays 3, additive): colour `connecting`
  (+ `connecting_border`); elements `conn_show_all`, `conn_show_all_label`, `conn_help`;
  deliberate-difference records for `connect` (labels `Connect` / `Connecting...` instead of the
  original's `Disconnect` for the not-connected state, the amber state), `device` (transport
  chooser items, `No USB`, `BT <name>`, wider list), `conn_show_all` and `conn_help` (our own),
  each with its reason. The record cap in `tests/test_layout_json.py` grows from 20 to 26.
- **FR-024 Docs.** `app/README.md` "Connecting" section: the button states, the device box, the
  Bluetooth scan, the per-OS permission steps, the Terminal-launch note (research R4.6) and the
  ad-hoc-signing re-prompt note (R4.7). specs/007 link-ui.md gets a "superseded by 009" note on
  the changed rows.

## Non-goals

- No new transport, no Windows USB support, no change to packet layouts or the protocol.
- No change to 007's link indicator, pending marks, write coalescing or lost-link reconnect.
- No rewording of 007's writer status texts (`Not applied: ...`); they keep the tooltip.
- No pairing/bonding UI, no BLE MTU negotiation, no multi-amp Bluetooth.
- No localisation (English only, as today).
- No real-hardware verification (constitution VI): macOS prompt behaviour is specified from
  bleak's source and documented TCC behaviour and stays unverified (research R10).

## Risks

- **Rebase on 008** (both touch `connection.ts` error text, `engine/methods.py`, `rpc.py`,
  versions): plan.md lists every file this feature touches; 008's -32014 code is used as defined
  there.
- **Status budget**: 16 characters at 11 px is an estimate (font metrics differ per OS); VM
  screenshots check Linux only, macOS/Windows fonts may clip `Connect failed`-length texts.
- **Quiet search hides attempts**: a USB amp that is found but fails to open shows the other
  error at once (not quiet), so real problems stay visible; tested.
- **Unbounded env-driven retries** stay for the VM; a user who sets `OCTAPRO_TRANSPORT=ble`
  keeps the 007 behaviour.
- **macOS permission behaviour** is unverified (R10); the wait threshold may need tuning on real
  hardware.
- **Cancelling an in-flight connect** relies on disconnecting after it completes; a slow BLE
  connect may still briefly connect before the disconnect (logged, tested with ble-sim
  `connect_ms`).

## Acceptance

1. vitest: the state, button, status, combo and scan-view tables of connection-ux.md are each
   tested row by row (`app/tauri/tests/connui.test.ts`), plus topbar, dropdown, connection
   dialog and connection manager tests for the click actions, retry policy, quiet search, final
   errors, cancel during connect, start-up per transport source.
2. pytest: `map_bleak_error` reason table (stub exceptions), `device.list` per kind, the
   simulation modes and the refusal of bad modes, updated `engine.hello` golden.
3. cargo test: `config_json` returns `transport_source` and `ble_kind` for env/settings/default.
4. VM scenarios (screenshots reviewed): `conn-disconnected-no-usb`, `conn-usb-found`,
   `conn-ble-scan-list`, `conn-ble-scan-empty`, `conn-ble-adapter-off`,
   `conn-ble-permission-denied`, `conn-connect-from-combo`, `conn-ble-scan-crowded` pass; every existing scenario still
   passes (updated expectations for the new labels and messages).
5. Layout: new elements and colour present, deliberate-difference records with reasons, contrast
   test passes.
6. Quality gate (constitution III) clean; public-repo review recorded in the PR.

## Unverified (needs the owner's Mac / a radio / the amp)

macOS prompt attribution and wording, denied/allowed transitions and whether a running engine
sees a later grant, re-prompt after an ad-hoc-signed update, the wait threshold, Windows WinRT
error wording, real RSSI and advertised names, BlueZ polkit wording (research R10).
