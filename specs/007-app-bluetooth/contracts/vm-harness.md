# Contract: VM scenarios for feature 007

Base: specs/001..003 `contracts/vm-harness.md` and `app/vm/` (QEMU guest, Xvfb, uhid shim,
`act.sh` screenshots, `packetcheck.py` on the shim's packet log, layout dump). New scenarios run
with `OCTAPRO_TRANSPORT=hid` (packets reach the shim, so packetcheck works) plus
`OCTAPRO_LINK_SIM=<profile>`, or with `OCTAPRO_TRANSPORT=ble-sim` (BLE framing, AmpState inside
the engine; packetcheck reads the engine's `--research-log` packet records instead of the shim
log). One screenshot per step; every scenario has an `.expect.json`.

## Harness additions

- `mixer-common.sh`: `launch_app` passes `OCTAPRO_LINK_SIM` through; new helpers
  `wait_link <regex> <seconds>` (polls the layout dump's `link.text`) and `link_level_is <level>`.
- Layout dump: `link: {visible, text, level}` and `pending_count`, plus `pending: [keys]`.
- `packetcheck.py`: new expectation `max_writes: {"cmd": "0x08", "selector": "0x03", "ch": 2,
  "max": N, "last_db": X}` (coalescing bound and final value) and `replayed: {...}` (a write seen
  after a reconnect).
- `metrics.py`: `input_to_display_ms` from the existing metrics lines (fader input -> displayed
  value) must stay < 50 ms in every 007 scenario.

## Scenarios

| Scenario | Setup | Steps (screenshots) | Checks |
|---|---|---|---|
| `link-good` | ble-sim + `latency_ms=400,jitter_ms=100,seed=1` | open (progressive read mid-way, then done) | text `Bluetooth: good link ... (simulated)`, level good; all channels loaded; read order master, 1..10 |
| `link-slow-drag` | hid + `latency_ms=3000,jitter_ms=900,seed=2` | open; drag CH2 fader for 2 s; screenshots during the drag (pending count > 0, `very slow link`), after settle (`0 pending` = no pending part) | `max_writes` gain CH2 <= 3 and last value = final; displayed value moved during the drag (input_to_display) |
| `link-stall-recover` | hid + `latency_ms=10000,jitter_ms=3000,drop=0.05,seed=3` | open (stalled pill `no reply for`), wait for load, mute CH3 (pending marker), wait applied | no `disconnected` event in the engine log; mute packet present once; level shows very slow after learning |
| `link-drop-replay` | ble-sim + `latency_ms=400,disconnect_at=40,seed=4` | open; change CH1 gain while connected; fault drops the link: `reconnecting (attempt N)`; edit CH1 gain again while reconnecting; reconnected | replayed gain CH1 equals the last edit; replay happened after the post-reconnect reads; no write for keys not edited; one verify READ_BLOCK of CH1 after the replay; no `a515` in the packet log (BLE heartbeat is the master read) |
| `dialog-connection` | ble-sim | Option > Connection...; tick Bluetooth; Scan (`Scanning...`, then 3 rows, OctaPro first); select row 1; Connect; reopen (row 1 `last used`); Copy log (`Log copied (N lines)`; clipboard text has no full address); Forget; Escape | dialog geometry within layout tolerance (fidelity on our own baseline), messages, config file in the guest has the documentation address only |
| `dialog-connection-noadapter` | real `ble` (no adapter in the guest) | Option > Connection...; tick Bluetooth; Scan | message is the ADAPTER_OFF or BLE_UNAVAILABLE sentence; app stays responsive |
| existing `mixer-*`, `dialog-*`, `engine-linux`, `smoke-cli` | hid, no simulation | unchanged | still pass (USB indicator hidden, packets unchanged except keepalive spacing) |

(`link-good` runs over `ble-sim` because the indicator is hidden over USB at good; `ble-sim`
scenarios check packets from the engine's research log.)

Screenshots are attached to the PR (constitution, VM run before merge). They show only simulated
addresses.
