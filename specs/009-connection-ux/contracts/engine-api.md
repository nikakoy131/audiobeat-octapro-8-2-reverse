# Contract: engine API delta for feature 009 (api_version stays 2, additive)

Base: specs/007-app-bluetooth/contracts/engine-api.md plus feature 008 (`USB_LIBRARY_MISSING`
-32014, `engine.hello.usb`). Additive only: an app that does not know the new method or fields
keeps working, and the app tolerates an engine without `device.list` (it falls back to an
unknown USB count, connection-ux.md section 4).

## New method `device.list` (engine-local, never queued, never opens a device)

Params `{transport: "usb" | "hid" | "fake"}`. Result `{count: int}`.

- `usb`: number of USB devices with VID `0x8888` PID `0x1234` (pyusb `usb.core.find(find_all=True,
  ...)` with the 008 backend; no claim, no open). Missing library -> error
  `USB_LIBRARY_MISSING` (-32014).
- `hid`: number of matching OS HID nodes (`oshid.default_backend().enumerate()`).
- `fake`: 1.
- `ble` / `ble-sim` or anything else: `INVALID_PARAMS`.
- Safe while connected (enumeration only). Listed in `engine.hello.methods`.

## Bluetooth error mapping (`transport/ble.py` `map_bleak_error`)

Map by `BleakBluetoothNotAvailableError.reason` before any name or message heuristics:

| bleak reason | Engine error | `data.reason` |
|---|---|---|
| `DENIED_BY_USER` | PERMISSION_DENIED -32012 | `denied` |
| `DENIED_BY_SYSTEM` | PERMISSION_DENIED -32012 | `restricted` |
| `DENIED_BY_UNKNOWN` | PERMISSION_DENIED -32012 | `unknown` |
| `POWERED_OFF` | ADAPTER_OFF -32011 | `powered_off` |
| `NO_BLUETOOTH` | ADAPTER_OFF -32011 | `no_adapter` |
| `NO_BLE_CENTRAL_ROLE` | ADAPTER_OFF -32011 | `no_central` |
| `UNKNOWN` | ADAPTER_OFF -32011 | `unknown` |

The existing word heuristics stay as the fallback for exceptions without a reason (BlueZ D-Bus
errors); they set `data.reason` to `powered_off` (off words), `no_adapter` (`no bluetooth
adapter`, `adapter not found`, `no adapters`, `serviceunknown`, D-Bus missing), `denied`
(permission words). The typed errors `AdapterOff` / `PermissionDenied` (`src/octapro/errors.py`)
gain an optional `reason` attribute; `map_exception` copies it into `data.reason`. `data.detail`
is unchanged.

## `ble.scan` result: dedupe

`sort_scan` first dedupes by address (strongest rssi and first non-empty name win), then sorts:
OctaPro first, then by rssi descending, ties by address (stable). Names are `""` when the
device advertises none (unchanged). bleak's `discover(return_adv=True)` is already keyed by
address; the dedupe covers the simulation and future backends.

## ble-sim scan simulation (VM and tests only)

Env `OCTAPRO_BLE_SIM_SCAN=<mode>[,prompt_ms=N]` (also `--ble-sim-scan`), read at engine start.
It affects only `ble.scan {transport: "ble-sim"}` and `device.connect {transport: "ble-sim"}`;
a real `ble` scan ignores it.

| Mode | `ble.scan` | `device.connect` ble-sim |
|---|---|---|
| `list` (default) | the 007 list: 2 x `AB OctaPro BLE` (-58, -81), `Other device` (-70) | as 007 |
| `crowded` | 1 x `AB OctaPro BLE` `...:53:01` (-72), `Headphones` `...:53:11` (-51), 8 unnamed (`""`, `...:53:20`..`...:53:27`, -53..-88), plus a duplicate of `...:53:20` at -60 and of the OctaPro at -79 (dedupe keeps -53 / -72) | as `list` (connects to the OctaPro) |
| `others` | only `Other device` (-70) and `Headphones` `00:00:5E:00:53:11` (-66) | DEVICE_NOT_FOUND |
| `empty` | `[]` | DEVICE_NOT_FOUND |
| `adapter_off` | ADAPTER_OFF, reason `powered_off` | same error |
| `no_adapter` | ADAPTER_OFF, reason `no_adapter` | same error |
| `permission_denied` | PERMISSION_DENIED, reason `denied` | same error |
| `restricted` | PERMISSION_DENIED, reason `restricted` | same error |
| `unavailable` | BLE_UNAVAILABLE | same error |

`prompt_ms=N` delays the scan answer by N ms (on the clock the engine uses; virtual in tests) to
reproduce the macOS permission wait. Unknown modes: the engine exits with code 2 and a stderr
message (as `--link-sim`). Addresses are documentation addresses (`00:00:5E:00:53:xx`) only.

## Unchanged

Error codes and names (plus 008's -32014), `ble.scan` sorting, `device.connect`, settings,
events, link stats, framing.
