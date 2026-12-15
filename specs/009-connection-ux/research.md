# Research: Connection UX (feature 009)

Date: 2026-12-15. Base: master 6a77709 (features 001-007 merged). Parallel: feature 008
(`008-macos-signing`, macOS ad-hoc signing, bundled libusb via `libusb-package`, new engine error
`USB_LIBRARY_MISSING` -32014, `engine.hello.usb`, app version 0.2.1; not merged at the time of
writing).

## R0 Owner feedback (verbatim intent)

The owner ran the released macOS app without an amp attached, only to try Bluetooth scanning:

1. "USB shows wrong state": the red button labelled `Disconnect` next to a fixed `USB1` combo
   reads as if the app were connected or a USB amp were present, although nothing was found; the
   status box showed clipped raw error text.
2. "Bluetooth connection functionality is not visible and usable": Bluetooth hides in Option
   menu item 7 `Connection...`.

## R1 Decisions (final, owner, full-auto)

- **D1** Keep the original's look and geometry as far as possible, but make states unambiguous:
  define the button label/colour per state (not connected: `Connect`; connecting/retrying:
  `Connecting...` with attempt info; connected: `Connected`), plus how a user cancels a retry or
  disconnects (click while connected/connecting). Record every deviation from the original in
  layout.json's deliberate-difference records and tests, with the reason.
- **D2** The device combo becomes the visible transport/device chooser: its items are the USB
  ports found (or a disabled `USB (none found)` entry when none) plus a `Bluetooth...` entry;
  choosing `Bluetooth...` opens the Connection dialog straight on the scan view (scanning starts
  at once); connecting from there switches the app to Bluetooth and the combo shows the device
  name (short) / `BT`. Option > `Connection...` stays as a second entry point. Decide how the combo
  behaves when the engine reports no USB device, how it shows the last used transport on start,
  and what auto-connect on start does per transport (no silent Bluetooth auto-connect on first
  run; USB keeps retrying as today but says `No amp found` honestly).
- **D3** Status text: a short friendly message per engine error code that fits the status box,
  never a raw code; full details in the Connection dialog log. Feature 008 also adds the
  DEVICE_NOT_FOUND text: the complete table is defined here and 008's subset is its prefix.
- **D4** Bluetooth must explain itself on macOS/Windows/Linux without hardware: scanning state,
  empty result text, adapter off, permission denied with exact OS steps, device rows with name and
  signal, OctaPro first and highlighted, other devices dimmed and selectable only behind an
  explicit `show all` toggle, a clear Connect action, progress and error states. Verify what
  macOS does when the app has no Bluetooth permission yet; specify the UI for each outcome; state
  what stays unverifiable.
- **D5** Testing: vitest for the state/label/colour tables and the combo rules; VM scenarios with
  `ble-sim` and the fake/hid transports (no amp, no radio): disconnected-no-usb, usb-found,
  ble-scan-list, ble-scan-empty, ble-adapter-off, ble-permission-denied, connect-from-combo;
  screenshots reviewed by the implementer; layout.json/golden updates. Version 0.2.2 or folded
  into 0.2.1 depending on 008 (R9).

## R2 Original app vs ours today

Reference screenshots (proprietary, local only, never committed):
`.worktrees/_ui-reference/20261211T161508Z/{01-launch,02-connecting,03-connected}.png`.

| Situation | Original vendor app | Ours today (master 6a77709) | Problem |
|---|---|---|---|
| Not connected | red button labelled `Disconnect` (it names the state, not the action); `USB1` combo fixed | identical copy: `Disconnect`, `USB1` (topbar.ts `connect.textContent = on ? "Connected" : "Disconnect"`; device items `USB1..USBn` with `Math.max(1, device_count)`) | reads as "connected, click to disconnect" and as "a USB amp is present" |
| Connecting | the original shows the same red button while it opens the device | no distinct state: `connection: "connecting"` renders as `Disconnect` | no feedback |
| Connected | green `Connected` | green `Connected` | fine; keep |
| Error | the original has no status text (window buttons in that corner) | `status` box (x 1100 y 2 w 96 h 24, 11 px, `overflow: hidden`) shows `errMsg(e)`: the raw engine message (e.g. `DEVICE_NOT_FOUND` or a pyusb `NoBackendError` text), clipped at ~16 characters | raw, clipped, unhelpful |
| Bluetooth | none (the original is USB only) | Option > `Connection...` (opt_item_7) -> `dlg_connection` with USB/Bluetooth tick boxes; user must tick Bluetooth, then press Scan | hidden two levels deep |

The original's wording `Disconnect` for the not-connected state is the root of complaint 1. We
keep the colours (red `#791d1a`, green `#2b8772`) and the rectangle, and change the words.

## R3 Exact current code paths

- **Start-up**: `app/tauri/src/main.ts` `start()` waits for `engine.hello`, reads `appConfig()`
  (Rust `app_config` in `app/tauri/src-tauri/src/main.rs`: `OCTAPRO_TRANSPORT` env overrides
  `settings.get().transport`, default `usb`), then `conn.attempt()` unconditionally, whatever the
  transport (so a saved `ble` auto-connects on every start, with the 1-2-4-8-15 s backoff forever).
- **Retry**: `Connection.attempt()` -> `open()` -> on error `dispatch connection disconnected`,
  `status = errMsg(e)` (raw `message`; only `-32001`/`NOT_CONNECTED` becomes `Link lost`), then
  `schedule()` -> `reconnecting` attempt N. No error is treated as final; USB retries every 2 s
  forever, BLE every 15 s forever. Every attempt dispatches `connection: connecting` (the button
  does not show it today, so no flicker yet).
- **Top button**: `views/topbar.ts` click -> `ctx.toggleConnection()` -> `Connection.userToggle()`:
  connected -> `userDisconnect()`; disconnected -> `user_connect` + `attempt()`; connecting ->
  nothing (cannot cancel).
- **Device combo**: `views/topbar.ts` builds `Dropdown` items from `device_count` (minimum 1, so
  `USB1` always) or `BT` over Bluetooth; `onPick` only sets `device_index` (no reconnect).
  `device_count` comes from `device.connect`'s result only; when nothing was ever found it stays
  at its initial 1.
- **Status**: `store.ts` `status` action sets `status_text`; `Connection.onEvent` also copies any
  engine `log` event of level `error` and `fatal` messages verbatim into the status box.
- **Connection dialog**: `views/dialogs/connection.ts`; opened only from `option-menu.ts`
  (TARGET 6). `newDialog()` in `store.ts` starts with the current transport ticked, no devices, no
  scan. Scan is manual; `errorSentence()` maps -32010/-32011/-32012/-32002/-32003/-32008; rows
  show every device (OctaPro or not), max 6, `name   -58 dBm`.
- **Engine**: `src/octapro/engine/methods.py` `ble_scan()` runs on its own thread;
  `_scan_real()` -> `bleak.BleakScanner.discover(timeout=seconds, return_adv=True)`; errors via
  `transport/ble.py` `map_bleak_error()`; `map_exception()` -> RPC codes. There is no way to
  count USB amps without connecting (`device.status.device_count` is set only by a connect).
  USB open (`transport/hid.py`) raises `ImportError` when pyusb is missing; a missing native
  libusb surfaces as pyusb `NoBackendError` -> `TRANSPORT_ERROR` with the raw class name (the
  probable source of the owner's clipped text on macOS, where the 0.2.0 bundle carries no libusb;
  008 fixes the bundle and adds `USB_LIBRARY_MISSING`).

## R4 macOS Bluetooth permission (CoreBluetooth via bleak 3.1)

Evidence: bleak 3.1.0 source (`bleak/backends/corebluetooth/CentralManagerDelegate.py`,
`scanner.py`, `bleak/exc.py`), the app bundle config (`app/tauri/src-tauri/Info.plist`,
`tauri.conf.json` resources), Apple's TCC model (documented behaviour, not tested here).

1. **What triggers the prompt.** The first creation of a `CBCentralManager` by the process. bleak
   creates one per `BleakScanner` / `BleakClient` (`CentralManagerDelegate.__init__`). The engine
   never creates one at start (`engine.hello`'s `ble_availability()` only imports modules, by
   design in 007), so the prompt appears on the first `ble.scan` (or the first `device.connect
   {transport: "ble"}`). Feature 009 keeps that: no Bluetooth call happens on start unless the
   user saved a Bluetooth amp earlier (R6).
2. **While the prompt is open.** `scanner.start()` awaits `wait_until_ready()`, which waits on
   `centralManagerDidUpdateState_` **without a timeout** ("This may take infinite time until the
   user clicks something"). `BleakScanner.discover(timeout=6)` therefore answers only after the
   user decides, plus the 6 s scan. The engine runs `ble.scan` on its own thread, so the app
   stays responsive; the dialog must explain the wait (FR-016).
3. **Denied.** `wait_until_ready()` raises `BleakBluetoothNotAvailableError` with
   `reason = DENIED_BY_USER` (authorization denied), `DENIED_BY_SYSTEM` (restricted, e.g. MDM or
   parental controls) or `DENIED_BY_UNKNOWN`. Every later scan fails the same way at once (the
   decision is stored by TCC).
4. **Powered off / no radio.** `POWERED_OFF`, `NO_BLUETOOTH` (unsupported), `UNKNOWN` (resetting).
5. **Bug found.** `map_bleak_error()` tests `"notavailable" in type(exc).__name__.lower()`
   before the permission words, and `BleakBluetoothNotAvailableError` contains `notavailable`, so
   **a denied permission is reported as ADAPTER_OFF** ("Bluetooth is off or no adapter was
   found") on macOS today. Feature 009 maps by `exc.reason` first (FR-020). The same reason enum
   is raised by the BlueZ backend (`NO_BLUETOOTH`, `DENIED_BY_SYSTEM`) and WinRT (`NO_BLUETOOTH`,
   `NO_BLE_CENTRAL_ROLE`, `POWERED_OFF`), so the fix helps all three platforms.
6. **Attribution.** The engine is a PyInstaller one-dir executable shipped in the bundle's
   resources (`tauri.conf.json` `"../../engine/dist/octapro-engine/": "engine/"`) and spawned by
   the Tauri shell. TCC attributes a privacy request to the *responsible process*; a child that
   is spawned normally (no responsibility disclaim) inherits the app bundle as responsible
   process, so the prompt names the app (OctaPro) and shows the bundle's
   `NSBluetoothAlwaysUsageDescription` ("OctaPro uses Bluetooth to connect to your amplifier.",
   present since 007). Without that key macOS would terminate the process on first access; it is
   present. When the app binary is started from Terminal, Terminal becomes the responsible process
   and the prompt names Terminal (README note, FR-024).
7. **Signing.** 008 ad-hoc signs the bundle. TCC keys a grant on the code identity; an ad-hoc
   identity changes with every build, so after an update macOS may ask again or show a stale
   OctaPro entry in System Settings that no longer applies (remove and re-add it). Unverified.
8. **Granting later.** After the user enables OctaPro in System Settings > Privacy & Security >
   Bluetooth, a new `CBCentralManager` should see `authorized`; whether the already running
   engine process sees it without a restart is unverified, so the help text says "then scan
   again; if it still fails, quit and reopen OctaPro".

**UI outcome per case** (spec FR-016/FR-017): first scan on macOS -> "Scanning..." then, after
seconds + 3 s without an answer, "Waiting for Bluetooth permission: answer the macOS prompt and
choose Allow."; allowed -> normal results; denied -> help with the System Settings path;
restricted -> help naming the administrator; off -> help to turn Bluetooth on.

## R5 Linux and Windows error sources

- Linux (BlueZ via D-Bus, `dbus-fast`): no adapter -> `BleakBluetoothNotAvailableError
  NO_BLUETOOTH` ("No Bluetooth adapters found"); powered off -> `org.bluez.Error.NotReady`;
  bluetoothd not running -> D-Bus `ServiceUnknown`; D-Bus policy denial ->
  `org.freedesktop.DBus.Error.AccessDenied` / `org.bluez.Error.NotPermitted`. Today's word lists
  already map these; 009 adds `data.reason`.
- Windows (WinRT): no adapter -> `NO_BLUETOOTH`; classic-only adapter -> `NO_BLE_CENTRAL_ROLE`;
  radio off -> `POWERED_OFF`. Desktop apps do not get a per-app Bluetooth permission prompt; the
  relevant switch is Settings > Privacy & security > Radios ("Let apps control device radios")
  for the denied case (rare).
- The VM guest has no adapter; 007's `dialog-connection-noadapter` shows the ADAPTER_OFF path for
  real `ble`. The other outcomes are produced by a ble-sim scan simulation (FR-021).

## R6 Start-up and auto-connect decision (D2)

| Start transport (source) | Today | 009 |
|---|---|---|
| none saved (first run) -> `usb` | retry every 2 s | unchanged retry, but quiet: button `Connect`, status `No amp found`, combo `No USB` (no `Connecting...` flicker) |
| `usb` / `hid` / `fake` | same | same as above |
| `ble` saved with a remembered address | retry forever (1, 2, 4, 8, 15 s) | visible: `Connecting...` / `Connecting (N)`, at most 3 attempts, then idle with `No amp found` |
| `ble` saved without an address | retry forever by name | no auto-connect; idle; `Connect` opens the scan view |
| `OCTAPRO_TRANSPORT` env (developer / VM) | auto-connect | unchanged (unbounded, as 007), so the 007 VM scenarios keep working |

The transport is saved only on a successful connect (unchanged from 007), so a first-run user
who only scans never switches the next start to Bluetooth.

## R7 Status box budget (D3)

The `status` rectangle (x 1100 y 2 w 96 h 24, 11 px system-ui, right aligned) cannot grow: the
Route button occupies x 958..1082 of the same row and the link indicator x 210..910. At 11 px a
character averages about 6 px, so the budget is **16 characters** (tested). Every status text is
written for that budget; the full sentence is the box's tooltip and goes to the dialog log.

## R8b Owner field report (2026-12-15, released macOS build, no amp in range)

The owner ran a Bluetooth scan on his Mac: the scan **worked** (so the permission prompt and the
allowed path work on macOS with the 0.2.0 bundle; denial is still untested). The dialog listed six
rows: one named (`LE_WH-1000XM4   -51 dBm`, headphones) and five with no name, showing only
`-53 dBm`, `-54 dBm` ... (unnamed BLE advertisers such as phones, trackers, earbuds). The message
line read `No amplifier found`, the counters line `No link statistics yet` although nothing had
ever been connected. Consequences folded into the spec (FR-025, FR-026): unnamed devices get a
defined label (`Unnamed device <last 4 hex of the address>`) and are hidden behind Show all with
the other non-amp devices; rows are deduped by address, sorted stably (OctaPro, named, unnamed;
then signal; ties by address) and change only when a scan answer arrives; the selection is kept by
address; at most 30 devices are kept and the six rows scroll; the summary reads `No OctaPro found,
N other devices nearby`; the counters line stays empty until a first connect. A new ble-sim mode
`crowded` reproduces the report (named, unnamed and duplicate entries).

## R8 Show-all toggle decision (D4)

The amp advertises as `AB OctaPro BLE` (engine `_is_octapro`: name starts with `AB OctaPro`).
Other nearby devices (phones, headphones, and many unnamed advertisers, R8b) are noise and connecting to them fails at the GATT
service lookup. Decision: rows show OctaPro devices only; a `Show all` tick box
(`conn_show_all`, unticked on every dialog open) adds the others, drawn dimmed, below the
OctaPro rows, selectable; Connect to such a row is allowed (it may be a renamed amp) and fails
with the normal sentence if it is not one. The message line counts the hidden ones.

## R9 Version (D5)

008 bumps the app to 0.2.1 (commit `32b4304` on its branch). Rule for the root agent at merge
time: if a tag `app-v0.2.1*` exists, 009 bumps to 0.2.2 (`app/Cargo.toml`,
`app/tauri/package.json`, `app/tauri/package-lock.json`, `app/tauri/src-tauri/tauri.conf.json`,
`tests/test_app_version.py`); if 008 is merged but 0.2.1 is not tagged yet, 009 folds into 0.2.1
(no bump); if 008 is not merged yet, rebase on it first (009 depends on its -32014 code and the
libusb bundle).

## R10 Unverifiable without a Mac + radio (or Windows + radio, or real amp)

- The macOS prompt's wording and its attribution to OctaPro rather than the engine (R4.6). (The
  allowed path itself works: owner's scan on macOS, R8b.)
- Denied/restricted transitions (the allowed path was observed, R8b), and whether a running engine sees a later grant (R4.8).
- Re-prompting after an ad-hoc-signed update (R4.7).
- The waiting-for-permission threshold feeling right (seconds + 3 s).
- Windows radio-off and Radios-privacy denial messages as raised by WinRT.
- Real RSSI values and the amp's advertised name in scan results; the signal-bar thresholds.
- BlueZ polkit denial wording on desktop distributions.

All are recorded as unverified in spec.md and the PR; the owner confirms on his Mac.
