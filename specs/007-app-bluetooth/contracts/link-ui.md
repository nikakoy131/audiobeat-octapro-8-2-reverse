# Contract: link indicator, pending state and Connection dialog (feature 007)

> Superseded in part by specs/009-connection-ux/contracts/connection-ux.md: the rows "Option menu
> entry", the Connection dialog messages and rows, and the counters line (`No link statistics
> yet` is dropped) are replaced there.

Our own additions (the original app is USB-only). They keep the original look: existing fonts,
the existing dialog frame (`views/dialogs/modal.ts`) and menu (`menu.ts`), colours from
`app/shared/layout.json`.

## Link indicator (`link`)

- Rectangle (layout.json `elements.link`): x 210, y 2, w 420, h 22, left aligned, 12 px label
  font. The row is empty in the original (logo at y 20, connect button at y 26).
- Content: `[bars] <transport>: <words>[, <pending>][ (simulated)]`
  - transport: `Bluetooth` (ble, ble-sim) or `USB` (usb, hid, fake).
  - bars glyph (inline SVG, 4 bars): good 3 lit, slow 2, very slow 1, stalled/reconnecting 0.
  - pending: `1 change pending` / `N changes pending`; omitted when 0.
  - round-trip `t` = `rtt_ms` (EWMA of the class that set the level), formatted `180 ms` below 1000 ms, else `2.3 s` (one decimal).

| State | Words | Colour |
|---|---|---|
| connecting | `connecting...` | `link_good` |
| good | `good link <t>` | `link_good` (#c8d0d8) |
| slow | `slow link <t>` | `link_slow` (#ffd23f) |
| very_slow | `very slow link <t>` | `link_very_slow` (#ff9a3c), bold |
| stalled | `no reply for <in_flight> ` (e.g. `no reply for 12 s`) | `link_alert_text` (#ffffff) on a `link_alert_bg` (#b3261e) pill |
| reconnecting | `reconnecting (attempt N)` | as stalled |
| disconnected | hidden (the red connect button already says it) | - |

Examples: `Bluetooth: good link 180 ms`; `Bluetooth: slow link 2.3 s, 4 changes pending`;
`Bluetooth: no reply for 12 s, 2 changes pending`; `Bluetooth: reconnecting (attempt 3), 1 change
pending`; `USB: slow link 650 ms (simulated)`.

- Visibility: Bluetooth always while connecting/connected/reconnecting; USB only at slow or worse
  (hidden at good, so the USB window looks as before).
- Engine-stuck rule: connected and no `event.link` for 5 s -> shown as stalled with the time since
  the last event.
- Click: opens the Connection dialog. Tooltip: op and block last / p95 / max round-trip, timeout,
  heartbeat interval, stale frames, MTU (with "below 185, the amp may not answer reliably" when
  `mtu_low`), seconds since the last valid reply.
- Contrast (tested from layout.json against `window_bg` #003467): good 8.0, slow 8.6, very slow
  5.9; alert text on its pill 6.5; all >= 4.5:1. No blinking or animation.
- One pure function `linkView(conn, stats, pending, simulated, now) -> {visible, text, level,
  bars, cls}` in `app/tauri/src/link.ts`; the view only renders it.

## Pending / failed controls

- A control whose write key is pending or waiting for more than 300 ms gets class `pending`:
  value text at 70 % opacity and a 1 px dotted `pending_outline` (#ffd23f) outline. `applied`
  removes it.
- `failed`: class `failed` (1 px solid `failed_outline` #ff9a3c) for 2 s, then the control shows
  the re-read value. Status text: `Not applied: <what> (<reason>)`, where `<what>` is e.g. `CH2
  gain`, `CH1 EQ band 12`, `master volume`, `CH3 mute`, and `<reason>` is `timeout`, `no
  connection`, `out of range`, `error`.
- Verify mismatch (BLE, spec FR-018a): status text `Amp shows CH2 gain -7.0 dB`; the control
  takes the amp's value without the failed style.
- After a reconnect, dropped (expired) changes: status text `N changes discarded (link was down
  for more than 60 s)`.
- Mapping key -> control: `gain:<ch>` fader + gain box, `eq:<ch>:<band>` band column (graph point,
  slider, table cells), `hpf:<ch>`/`lpf:<ch>` filter panel, `delay:<ch>` delay box, `master` main
  fader + box, `mute:<ch>`, `phase:<ch>`, `spk:<ch>`, `pass:<ch>`, `master_mute`, `src_low`,
  `src_high`, `route:<ch>:<input>` route cell, others: no control marking (count only).

## Initial read display

- While channels are loading: status text `Reading n/10`; a not-yet-loaded strip shows
  `--` in its boxes, its fader at the bottom and is drawn at 50 % opacity; edits there are ignored.
- The selected channel's EQ/filter panels show `--` until it is loaded.

## Option menu entry

`opt_item_7` "Connection..." under "Software Version"; `opt_menu` grows from h 132 to 154.

## Connection dialog (`dlg_connection`)

Modal in the existing frame, title `Connection`, close box `dlg_connection_close`. Rectangle
x 400, y 200, w 400, h 300 (centred); children (layout.json ids):

- `conn_usb`, `conn_ble`: tick boxes like the sensitivity dialog's, labels `USB`, `Bluetooth`.
  Exactly one ticked. Ticking Bluetooth does not connect by itself.
- `conn_scan`: button `Scan` (Bluetooth only; while scanning `Scanning...`, disabled).
- `conn_row_1..6`: list rows `name   -58 dBm` (+ `  last used` for the remembered address). The
  address is shown only in the row tooltip, shortened to the last two octets (`...:53:01`).
  Click selects a row.
- `conn_connect`, `conn_disconnect`, `conn_forget`, `conn_copy_log`: buttons. Copy log puts
  `link.log` on the clipboard and says `Log copied (N lines)`. Connect uses the ticked transport and
  the selected row (Bluetooth) or device index (USB); on success the transport and device are
  saved (`settings.set`). Forget clears the remembered address.
- `conn_msg`: one line for messages: the error sentences of contracts/engine-api.md, `Found N
  devices`, `No amplifier found` (scan returned no OctaPro), `Connected to <name>`.
- Keyboard: Escape closes, Enter = Connect, arrow keys move the row selection.
- Over `ble-sim` the rows show the simulated devices; under the real `ble` transport in the VM
  the expected message is the ADAPTER_OFF or BLE_UNAVAILABLE sentence.

## Reconnect resilience additions (FR-029)

- The first retry after a lost link is immediate (0 s), then 1, 2, 4, 8, 15 s (USB: 0 s, then 2 s).
- From the loss until its re-read every channel is marked unloaded (dimmed, `--`); waiting edits
  overlay the re-read values and are replayed after the reads.
- Connection dialog: element `conn_stats` (x 416 y 474 w 368 h 20, text style of `conn_msg`)
  shows `Drops N  Reconnects N  Avg 1.3 s  Longest 4.0 s` (`-` when unknown, `No link statistics
  yet` before the first `event.link`). The dialog is 324 px high; `conn_msg` moved to y 498.
  "Copy log" puts the engine's connection summary lines in front of the log lines.
