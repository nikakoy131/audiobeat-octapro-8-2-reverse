# Research: Dialogs of the desktop app

**Feature**: 003-app-dialogs | **Date**: 2026-12-11

This file is self-contained: the implement agent reads only this folder. Part A copies the facts
from features 001/002 and the protocol reference that this feature needs. Part B records the
owner's final decisions. Part C records the planning decisions (Decision / Rationale /
Alternatives). Nothing here is copied from vendor files; the original UI is described in our own
words, and all numbers (positions, colours) are our own measurements and approximations.

---

## Part A — Facts carried over

### A1. What already exists on this branch (feature 002, base commit 84ce403)

| Area | Path | State |
|---|---|---|
| Packet builders | `src/octapro/protocol/packet.py` | Every write of the vendor app with its value ranges and channel-0 guards (A3) |
| Preset file helpers | `src/octapro/commands/preset_io.py` | `channel_payload_to_dat_block(payload)`, `serialize_dat(blocks)`, `dat_channel_packets(ch, include_flat_eq=True)` (the import's packet list, routing excluded); `src/octapro/protocol/dat.py` `parse_dat(path, warn=...)` |
| Engine sidecar | `src/octapro/engine/` (`rpc.py`, `methods.py`, `serialize.py`, `poller.py`) | JSON-RPC 2.0 over stdio, `api_version` 1, methods in A5 |
| Stateful amp model | `src/octapro/transport/amp_state.py` (`AmpState`) | Applies every builder's packet; serves READ_BLOCK and keepalive; used by `transport/fake.py` and by the VM emulator `scripts/uhid_shim.py` (A6) |
| Golden transcripts | `tests/golden/engine/*.jsonl` | `hello_connect_read`, `eq_writes`, `errors`, `events`, `mixer_writes`, `mixer_solo`, `mixer_errors`, `mixer_read_all`; checked by `tests/test_engine_golden.py` |
| Frozen engine | `app/engine/` (PyInstaller spec, `build.sh`, `smoke_client.py` incl. `--mixer`) | ~27 MB |
| Rust client | `app/crates/engine-client/` | spawn, JSON-RPC, restart-once, keyed `Coalescer` |
| Tauri shell | `app/tauri/src-tauri/` (`main.rs`: `engine_call`, `write_coalesced`, `write_flush`, `write_drop`, `app_config`, `layout_dump`, `metrics_line`; `tauri.conf.json` 1200×700, version 0.1.0; `capabilities/default.json`) | no plugins yet |
| Web UI | `app/tauri/src/` (`store.ts` pure reducer with `Action` union, `writer.ts`, `connection.ts`, `format.ts`, `scales.ts`, `layout.ts`, `layout-dump.ts`, `types.ts`, `dom.ts`, `theme.css`; `views/` `topbar.ts`, `eq-graph.ts`, `eq-table.ts` (PEQ/Pass/RST), `eq-sliders.ts`, `xover.ts`, `strips.ts`, `main-strip.ts`, `link-row.ts`, `car.ts`, `dropdown.ts`, `widgets.ts` (`inactiveButton`), `assets.ts`, `ctx.ts`) | Route/Option/Bridge/Save/Call drawn inactive; RST resets the selected channel at once |
| UI tests | `app/tauri/tests/*.test.ts` (vitest + happy-dom) | |
| Shared geometry | `app/shared/layout.json` version 3: `elements` map id → `{x,y,w,h, ref:{x,y,w,h}, tol?}`, `repeat`, `plot`, `scales`, `car`, `deliberate_differences` (D1 status text, D2 logo, D3 car), `fidelity {default_tol 4, ref_offset {200,150}, baselines {connected: 15-eq-band-selected.png, disconnected: 01-launch.png}}` | |
| VM harness | `app/vm/` | A6 |
| Build-only CI | `.github/workflows/app-build.yml` | ubuntu-22.04, macos-latest, windows-latest: engine + Tauri, no tests |

### A2. Device and transport facts

- VID `0x8888`, PID `0x1234`; USB HID control transfers on interface 4. Every OUT packet is 256
  bytes: `[e0 a2] [CMD] [00] [ADDR u16 LE] [selector bytes 6,7] [checksum] [data…]`.
- Channel address `0x00b7 + ch × 0x0100` (CH1 `0x01b7` … CH10 `0x0ab7`; master `0x00b7`).
- A session-open packet is sent automatically on connect; keepalive every 0.45 s (USB) carries
  the master volume and the current low source (0 high level, 1 low level, 2 optical, 3 USB
  audio) → engine `event.knob`.

### A3. Protocol of every control in this feature (all builders exist)

| Control | Builder / helper | Wire form (examples) | Notes |
|---|---|---|---|
| Routing cell | `routing_row_from_block(block)` + `build_routing_row(ch, row, {name: pct})`; `routing_levels(row)` decodes | CMD `0x20` @ `0x0Nb7`; row `pkt[6:35]` = READ_BLOCK data `[0:29]`; crosspoint byte = `0x80 + percent`; checksum `[35]` | Crosspoint names (`constants.ROUTING_CROSSPOINTS`): `HL-1..HL-6` bytes 7..12 (high-level inputs), `LL-1..LL-6` bytes 15..20 (low-level RCA inputs), `BT-L` 23, `BT-R` 24, `UDISK-L` 25, `UDISK-R` 26, `OPT-L` 27, `OPT-R` 28, `USB-L` 31, `USB-R` 32; bytes 29..30 and 33..34 not understood, always written back unchanged. **Read-modify-write**: the original writes back exactly the row it read with only the edited byte changed. The grid has one set of IN-1..IN-6 columns: with low source High Level an IN edit lands in the HL bank, with Low Level in the LL bank (captured 2026-12-09); Optical / USB audio not captured (C4). |
| Bridge | `build_link_reset()` then `build_bridge(on)` | link reset `e0 a2 1c 00 b7 00 21 01 00 02 00 … c6`; bridged `…1c 00 b7 00 28 01 00 … 00 c0 00 80 … 4d`, unbridged `… 40 … cd` | CMD `0x1c` channel-group table; the original always sends the link reset first (its dialog warns that bridging clears links); CLI `write bridge` sends the same two packets |
| Preset save Mn | `build_preset_save(n)` | `e0 a2 08 00 b7 00 06 82 00 00 00 1f` (M2) | CMD `0x08` sub `0x06`, byte 7 = `0x80 | slot` |
| Preset recall Mn | `build_preset_recall(n)` then `build_link_reset()` | `e0 a2 08 00 b7 00 06 05 00 00 00 a2` (M5) | The device applies the preset on the recall packet; the original then sends the link reset and re-reads every channel. Recall restores gain, delay, HPF/LPF, speaker type, EQ, phase; **not** mute, EQ bypass or routing (live-confirmed) |
| Active preset | master block byte `[7]` (1..6) | `master.read` → `preset_slot` | live-confirmed; the emulator sets it on save and recall |
| Sensitivity | `build_sensitivity(code)` | `e0 a2 05 00 b7 00 70 00 07` (6 V) / `…70 01 08` (20 V) / `…70 02 09` (36 V) | not read back |
| Noise gate get | `build_noise_gate_get()` | `e0 a2 04 00 b0 00 12 a2 94` | triggers a floor measurement; the value is read from the master block `[27:31]` (`noise_gate_db`, factory −88.0) |
| Noise gate set | `build_noise_gate_set(db)` | `e0 a2 08 00 b7 00 12 00 00 b0 c2 1b` (−88.0) | float32 dB; the builder has no range check; manual: factory setting, do not change by hand |
| Noise gate on/off | `build_noise_gate_onoff(on)` | `e0 a2 05 00 b7 00 29 00 c0` (off) | not read back |
| EQ reset current | `build_eq_reset(ch)` | `e0 a2 05 00 b7 00 07 03 a1` (CH3) | selector `0x07` at the master address, channel in byte 7 |
| EQ reset all | `build_eq_reset(constants.EQ_RESET_ALL)` | `e0 a2 05 00 b7 00 07 ff 9d` | the original's "reset all" dialog option (live-captured 2026-07-06) |
| Preset file export | READ_BLOCK CH1..10 → `channel_payload_to_dat_block` → `serialize_dat` | US002 file, 2387 bytes = `US002` magic + 10 × 238-byte blocks + 2-byte footer | |
| Preset file import | `parse_dat` → `dat_channel_packets(ch)` per channel in channel order | per channel: gain, delay, speaker type (if 1..6), HPF, LPF (a filter whose values the builder refuses is skipped with a warning), 31 EQ bands | routing is NOT applied (read format ≠ write format) |
| Firmware text | `device.connect` result `firmware` / master block `[95:134]` | e.g. `A239-A-DP603-U5.6-250110-DSP1452-BMP885` (also in the emulator) | |

**Forbidden** (no builder, no engine method, no UI path): factory reset — the original sends
`e0 a2 05 00 b7 00 01 cc 64` (the mute selector `0x01` at the master address with byte 7
`0xcc`); `build_channel_flag` refuses channel 0 for that reason. CMD `0x0a` to channel 0 (it
switches the input source). Firmware update: the original's upgrade dialog is created hidden and
never shown in the OctaPro app (docs/findings/FIRMWARE.md); it uses a separate update mode of the
device and is out of scope.

### A4. What the amp reports back

| Value | Source |
|---|---|
| Routing row (both banks, BT/UDISK/OPT/USB), mute, phase, gain, delay, HPF/LPF, speaker type, 31 EQ bands | channel READ_BLOCK (data `[0:29]` = routing row) |
| Active preset slot, master volume, noise-gate threshold, firmware | master (CH0) block |
| Master volume + low source (live) | keepalive → `event.knob` |
| EQ bypass, master mute, high source, link groups, bridge, delay unit, sensitivity, noise-gate on/off | **not read back** (session-only in the app) |

### A5. Engine API version 1 as it is (from features 001/002)

Methods: `engine.hello`, `engine.shutdown`, `device.connect {transport, device_index?}` →
`{state, transport, firmware, device_count}`, `device.disconnect`, `device.status`,
`channel.read {ch}`, `channel.read_all {}`, `master.read`, `eq.set_band`, `eq.set_bypass`,
`eq.reset {ch}` (single channel only), `channel.set_gain`, `channel.set_mute`,
`channel.set_phase`, `channel.set_delay`, `channel.set_speaker_type`, `channel.solo`,
`xover.set_hpf`, `xover.set_lpf`, `master.set_volume`, `master.set_mute`, `source.set_low`,
`source.set_high`, `link.set`, `delay.set_unit`, `events.subscribe {topics}`. Events
`event.connection`, `event.knob`, `event.log`. Every write accepts `dry_run` and returns
`WriteResult {sent, applied, packet_hex, packets_hex?}`. Error codes −32700..−32603 (JSON-RPC),
−32001 NOT_CONNECTED, −32002 DEVICE_NOT_FOUND, −32003 TIMEOUT, −32004 OUT_OF_RANGE (builder
`ValueError` text in `data.message`), −32005 FORBIDDEN, −32006 TRANSPORT_ERROR, −32007
UNSUPPORTED_TRANSPORT, −32008 BUSY. Compatibility rule: additive changes (new method, new optional
param, new result field, new event, new error code) keep `api_version` 1; `engine.hello.methods`
lists every method.

ChannelState today: `{ch, gain_db, delay_ms, muted, phase_inverted, speaker_type, hpf, lpf, eq[31],
eq_bypass}`; MasterState: `{volume_db, preset_slot (1..6 or null), noise_gate_db, firmware}`.

### A6. VM harness facts (from 001/002)

- Local QEMU VM (Debian 13) with the emulator, wine and the original app; harness wrappers in
  `app/vm/`: `vm.sh start|stop|status`, `sync.sh`, `build.sh engine|tauri|all` (host builds,
  user-space toolchains), `push-artifacts.sh` (tar over ssh), `run-scenario.sh <name>`,
  `run-all.sh` (writes `summary.md`), `act.sh "<label>" <shot> -- <xdotool args>` (writes
  `### <label>` into the emulator log, acts, screenshots `NN-<shot>.png`), `check.sh`,
  `doctor.sh`, `measure.sh`, `assert_untracked.sh`. Configuration only by environment
  (`OCTAPRO_VM_DIR`, `OCTAPRO_VM_SSH_CONFIG`, `OCTAPRO_VM_HOST`, `OCTAPRO_UI_REF`, …).
- Helpers: `geom.py` (coordinates from `layout.json`), `pixel.py`, `crop.py` (zoomed crops,
  output only under `app/vm/out/`), `packetcheck.py` + `check_packets.py` (expectation kinds
  `last_eq_band`, `addr_for_ch`, `absent_addr`, `builder_packets` (`{builder|helper, args}`
  ordered subsequence, helper e.g. `solo_packets`), `count_cmd`), `expected_values.py`,
  `fidelity.py` (rectangles of the layout dump vs `ref`, `fidelity.json/md`, side-by-side and blend
  images) + `visualdiff.py` (per-region mean absolute colour difference and ink position, fixed
  `REGIONS` of the main window; `visual.json/md`), `runsummary.py`, `delaymap.py`, `wm_close.py`.
- Scenario run: Xvfb `:99` 1600×1000×24; emulator started as root in the guest (stateful by
  default; `--stateless` restores the old static replay); `mixer-common.sh` has `launch_app`,
  `click <label> <shot> <element-id>`, `click_at`, `drag`, `snap_dump <name>`, `xy` (geom). The
  app is started with `OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE=… OCTAPRO_LAYOUT_DUMP=…
  WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`, moved to (0,0), one inert click,
  wait for the green button. Every `.expect.json` contains the channel-0 guards `absent_addr`
  `{cmd 0x0a, addr 0x00b7}` and `{cmd 0x05, addr 0x00b7, selector 0x01}` (the latter also
  catches a factory reset).
- Gotchas: no window manager in the guest; the first click after launch may be dropped; `xdotool
  type` swallows every following argument (typing is always the last argument of its own act
  call); keyboard focus is flaky, click first; the original app needs one click on its connection
  button and shows a grey "uploading data" tips window that must be closed.
- Reference screenshots of the original (local-only, proprietary, never committed): the 45-step
  walk `ref-original`, newest run in the 002 working copy under
  `app/vm/out/ui-reference/20261211T161508Z/` (older identical runs in the 001 working copy); the
  original window sits at (200, 150) of the 1600 × 1000 screen. The harness reads them from
  `OCTAPRO_UI_REF`. Dialog baselines: `42-routing-matrix.png`, `44-link-row.png` (no dialog),
  `46-option-menu.png`, `49-option-language.png`, `53-dialog-factory-reset.png` (not built),
  `56-dialog-sensitivity.png`, `59-dialog-noise-gate.png`, `62-dialog-firmware-version.png`,
  `65-dialog-software-version.png`, `67-dialog-bridge.png`, `69-dialog-save.png`,
  `71-dialog-load.png`, `74-dialog-load-import.png` (the system file dialog under wine).
- Never run the emulator on the host; another unrelated QEMU VM runs on the host (tap0), never
  touch it. 4 cores: one heavy job at a time; a cold Tauri build takes about 15 minutes.

### A7. The original's dialogs, described in words (our measurements)

Coordinates are window-relative (screenshot minus (200, 150)), measured by eye (±3 px); task T005
re-measures them with `crop.py` and records the final numbers in `layout.json`.

**Common look**: dialogs are modal panels drawn on top of the main window without dimming it; a
dark-blue title bar (about 37 px high, colour close to the panel header `#005695` but darker, title
text left-aligned in light grey ~14 px) and a white "×" close button in a small light square at the
title bar's right end; the body is mid grey (`#7f7f7f`-ish) with light-grey text; buttons are dark
grey/black rectangles with light text (selected/highlighted bright blue `#1997ff`). Dialogs do not
close with Escape; only × , Cancel or their action closes them. Menus close with Escape or a click
outside.

**Route matrix (Route pill toggled on)**: the Route pill (958, 2, 124 × 21) turns bright blue. A
panel (8, 57, 1184 × 401) with a dark background replaces the EQ section and the HPF/LPF panels.
Header: 14 column labels at y ≈ 100 (IN-1 … IN-6, BT-L, BT-R, UDISK-L, UDISK-R, OPT-L, OPT-R,
USB-L, USB-R) each under a small white down-arrow at y ≈ 78; column centres x = 55 + 78 (c − 1)
(c = 1..14, cell width about 77). Ten rows CH1..CH10, row centres y = 129 + 34 (r − 1), row height
34, alternating very dark row backgrounds with thin separators; right of the grid a white right-
arrow and the label "CH1".."CH10" at x ≈ 1118..1170. Cells show integers 0..100 centred; odd
columns (left inputs IN-1, IN-3, IN-5, BT-L, UDISK-L, OPT-L, USB-L) in orange, even columns in
blue. The selected cell has a grey background with its value selected in an edit box. A small
dark button "RST" at (1118, 84, 36 × 23). The strip row and car panel stay unchanged below.

**Option menu**: a grey vertical menu (936, 53, 178 × 132) right under the Option button, six
entries of 22 px height in small light text: Language (with a ▸), Factory Reset, Sensitivity,
Noise gate threshold, Firmware Version, Software Version; the hovered entry is bright blue. The
Option button itself turns bright blue while the menu is open. Language opens a sub-menu (1112,
54, 126 × 44) with "English" and "Ukrainian" (written in Ukrainian).

**Factory reset** (not built): "Tips" dialog (433, 213, 315 × 194), a warning that the operation
restores factory settings, OK / Cancel.

**Sensitivity**: dialog (450, 220, 280 × 180) titled "Sensitivity"; three rows with a small check
box at x ≈ 506 and labels "Sensitivity 6V", "Sensitivity 20V", "Sensitivity 36V" at y ≈ 265, 315,
365; 6 V ticked on first open.

**Noise gate**: "Tips" dialog (433, 230, 315 × 170): a centred caution line (keep the volume at
minimum) at y ≈ 287; "Noise gate" label with an ON/OFF box (612, 307, 43 × 17) at y ≈ 315; a dark
numeric field (465, 340, 101 × 25) showing "-88.0"; buttons "Get" (577, 340, 63 × 25) and "Set"
(652, 340, 73 × 25).

**Firmware Version**: "Tips" dialog (412, 245, 357 × 130) with the firmware text centred (clipped
at both ends in the original because it is wider than the box). **Software Version**: "Tips"
dialog (433, 245, 315 × 130) with the vendor tool's version text centred.

**Bridge**: dialog (284, 194, 613 × 232) titled "Bridge"; a line saying that using bridge clears
the existing Link (y ≈ 251, clipped at the right in the original); a check box (529, 300, 19 × 19)
with "CH7 Bridges with CH8"; "OK" (484, 362, 61 × 19) and "Cancel" (635, 362, 61 × 19).

**Save**: dialog (411, 195, 359 × 232) titled "Save"; "Save as built-in sound effects:" (y ≈ 257);
six buttons in two rows of three: M1 (437, 273, 89 × 27), M2 (545, 273), M3 (652, 273), M4..M6 at
y 310; the amp's active memory blue, others black; "Save as a computer file:" (y ≈ 353); a rounded
dark "Export" button (641, 367, 97 × 35). **Load** ("Call"): identical layout, title "Load",
"Load built-in sound:", "Load the computer file:", "Import".

**Export / Import**: the system's file dialog (under wine a Windows-style one) with a file-name
field, a type filter listing the preset file types (`.dat` and a second type `.sce` that this
project does not understand) and Open/Save and Cancel.

**EQ RST**: per PROTOCOL.md the original offers "reset all" as a dialog option of RST; its look was
not captured in the walk (RST was never clicked). Task T006 captures it (opened, screenshotted,
cancelled).

**Link>>**: clicking it opens nothing (walk step 44). There is no link dialog.

### A8. Emulator state (2026-12-11)

`scripts/uhid_shim.py` feeds every write to `AmpState`, so reads show what was written: routing
rows, mute, phase, fader, delay, HPF/LPF, speaker type, EQ bands, active preset slot, master
volume, noise-gate threshold, input source / per-source volume. Preset slots M1..M6 are seeded
with the seed state; save snapshots CH1..10 blocks into the slot and sets master byte `[7]`;
recall restores the snapshot (channel blocks only) and sets `[7]`. EQ reset flattens band gains.
Session-only writes (EQ pass, master mute, high source, link/bridge, delay unit, sensitivity,
noise-gate on/off) are kept internally (tests only). Factory reset would restore the seed state
(never sent by this app). Seed routing: CH k gets HL-k and LL-k at 100 (k = 1..6), CH7/CH8 get
input 1 and 2 at 50, CH9 = input 1, CH10 = input 2; BT/UDISK/OPT/USB L to odd channels and R to
even channels at 100 (CH7/CH8 both at 50). Both banks are identical in the seed. The seed master
block reports preset slot 2 and noise gate −88.0.

---

## Part B — Owner decisions (final, 2026-12-11)

1. **Goal**: a usable desktop app (Linux tested; macOS/Windows build-only). Feature 003 adds the
   dialogs the original main window opens from its top-bar buttons (Route, Option, Bridge, Save,
   Call) and anything else it opens as a dialog from the main window (list taken from the
   reference walk), with the same layout, skin and workflow, our own redrawn assets.
2. **Technology**: web UI in Tauri 2 + the Python engine sidecar (JSON-RPC over stdio); extend the
   engine contract additively; every write uses an existing builder; golden transcripts. The
   emulator is stateful: use read-back in scenarios.
3. **Protocol scope**: only what PROTOCOL.md / the CLI support: routing matrix (CMD 0x20 rows,
   both banks, read-modify-write), bridge (link reset first), presets M1..M6, input sensitivity,
   delay unit (already in 002), channel link (already in 002), noise gate since the original
   exposes it. **Dangerous**: factory reset and firmware upgrade MUST NOT be implemented or
   reachable; listed as out of scope with the reason. `.dat` import/export: included because the
   original's Save and Load dialogs (opened from the main window) open them.
4. **Fidelity**: same layout/skin/workflow; verified with the harness (rectangle fidelity and the
   per-region pixel scores now on the branch).
5. **Quality**: tests on Linux only, in the QEMU VM against the emulator, a screenshot after every
   step; reuse the 001/002 harness; packet checks against builders; expected values from the
   emulator state. Original-app dialogs that change device state are never confirmed. Builds on
   the host; the VM only runs the emulator, wine and built binaries; no toolchains in the VM; the
   other VM is not ours. One heavy job at a time; run only touched scenarios during work and the
   full run at the end.
6. **No pushes** until the owner has a usable app and has seen the VM run with screenshots. The
   constitution and the CLAUDE.md Autoflow section are not edited.
7. **Follow-ups (plan.md only)**: settings/preferences, BLE (v2), installers/signing,
   Windows/macOS HID transport and testing, firmware, real-hardware verification.

Constitution 1.1.0 (local branch `chore/constitution-1.1.0`, treated as in force; this worktree
still contains the 1.0.0 file): app gate (`cargo fmt --check`, `cargo clippy --workspace -- -D
warnings`, `cargo test --workspace` in `app/`; `npm ci && npm run typecheck && npm test` in each
npm project under `app/`), Linux-only tests, VM end-to-end run with screenshots before merge,
build-only macOS/Windows CI.

---

## Part C — Planning decisions

### C1. Dialog list (from the walk)
- **Decision**: build the Route matrix view, the Option menu (+ Language sub-menu, Sensitivity,
  Noise gate, Firmware Version, Software Version), Bridge, Save, Load, the EQ RST choice, and the
  Export/Import file dialogs. Draw Factory Reset and Ukrainian as disabled menu entries. No link
  dialog (none exists). No firmware-upgrade entry (hidden in the original).
- **Rationale**: owner decision 1 and 3; disabled entries keep the menu's layout identical while
  making the dangerous action unreachable.
- **Alternatives**: hide Factory Reset (changes the menu height and order vs the original);
  implement it behind a confirmation (forbidden by the owner).

### C2. Modal framework (UI)
- **Decision**: one generic `views/dialogs/modal.ts` builds the frame (title bar, title, × button,
  grey body) at a rectangle from `layout.json`, appends an invisible full-window blocker under it
  (captures clicks so the main window ignores input; no dimming), and is closed only by ×, Cancel
  or an action. Menus use `views/dialogs/menu.ts` (close on Escape / outside click / pick). Store
  field `dialog: DialogState | null` (data-model.md); the reducer opens/closes dialogs; views render
  from state, so happy-dom tests cover every dialog.
- **Rationale**: identical look for eight dialogs; testable without a browser.

### C3. Engine API additions (api_version stays 1, additive)
- **Decision**: new methods (contracts/engine-api.md): `routing.set {ch, changes, dry_run?}`,
  `bridge.set {on, dry_run?}`, `preset.save {slot, dry_run?}`, `preset.recall {slot, dry_run?}`,
  `preset.export {path}`, `preset.import {path, dry_run?}`, `sensitivity.set {level, dry_run?}`,
  `noise_gate.measure {dry_run?}`, `noise_gate.set_threshold {db, dry_run?}`,
  `noise_gate.set_enabled {on, dry_run?}`; extended: `eq.reset {ch} | {all: true}`; new optional
  ChannelState field `routing`; new event `event.progress`; new error code −32009 FILE_ERROR. Every
  sending method uses exactly the builders/helpers of A3. Still no method for factory reset,
  firmware update or raw packets.
- **Rationale**: the compatibility rule allows additive changes; composite methods (bridge, recall,
  import) keep the original's packet sequences atomic and identical to the CLI.
- **Alternatives**: client-side sequences of single packets (would need new single-packet methods
  such as a bare link reset — exists as `link.set {groups: []}` — but splits the atomic sequence
  and doubles the golden work); a generic send-packet method (bypasses safety; rejected).

### C4. Matrix input bank and matrix RST
- **Decision**: IN-1..IN-6 map to `HL-n` when the low source is High Level and to `LL-n` when it is
  Low Level (captured). For Optical and USB audio the bank is taken from a capture in the original
  (task T006, scenario `ref-dialogs`: with each of the four low sources selected, type a distinct
  value into an IN cell and read which byte the emulator log shows changed). Working default until
  then: every source other than High Level → `LL-n`. The same capture clicks the matrix RST: if a
  confirmation dialog appears it is cancelled (screenshot only) and RST stays inactive; if packets
  are sent at once, they are decoded; RST is implemented only if they are CMD `0x20` rows the client
  can produce with `routing.set` (it then sends the same rows); otherwise RST stays drawn but
  inactive and becomes deliberate difference D4. Result recorded in this file (C4 evidence) and as
  plain numbers/flags in `layout.json` (`route.in_bank`, `route.rst`).
- **Rationale**: no protocol claim without evidence (constitution IV); typing into a matrix cell
  and switching the low source are not dialogs and only change the emulated amp.

- **C4 evidence (2026-12-12, scenario `ref-dialogs`, run 20261212T144453Z, emulator only)**: with
  low source High Level a typed IN-3 value (37) produced a CMD `0x20` row with `HL-3=37%`; with Low
  Level (38 in IN-4), Optical (39 in IN-5) and USB audio (40 in IN-6) the changed byte was
  `LL-4=38%`, `LL-5=39%`, `LL-6=40%`. So `in_bank` = high_level `HL`, low_level `LL`, optical `LL`,
  usb_audio `LL` (`route-map.json`, values copied into `layout.json route.in_bank`). Clicking the
  matrix RST opened a confirmation dialog titled "Tips" ("Output clear or restore to default" with
  buttons Clear / Default / Cancel) and sent no packet; it was cancelled with Escape and never
  confirmed. What Clear and Default write was therefore NOT captured, so `route.rst` = `inactive`
  (the button is drawn, inert, with a tooltip). Open item for the owner: capture Clear/Default
  against the emulator if matrix RST should work.

### C5. EQ RST choice
- **Decision**: T006 also clicks the EQ RST button in the original, screenshots what opens and
  cancels/closes it (never confirms). The dialog is then built after that screenshot's layout
  (title, texts, buttons measured with `crop.py`). If the capture shows no dialog (RST acts at once),
  US5 is dropped, feature 002's immediate single-channel reset stays and the finding is recorded
  here. The "all channels" action calls `eq.reset {all: true}` then `channel.read_all`; "current"
  calls `eq.reset {ch}` then `channel.read {ch}`.
- **Rationale**: PROTOCOL.md mentions the dialog option but not its look.

- **C5 evidence (2026-12-12, same run)**: clicking the EQ RST button opened a "Tips" dialog
  "Reset all or current EQ" with buttons All / Current / Cancel and sent no packet; Escape closed
  it with no packet. US5 stands. Measured with `crop.py`: frame (433, 213, 315, 194), title bar 37 px,
  buttons All (461, 343), Current (548, 343), Cancel (635, 343), each 84 x 26 (window-relative);
  rects are in `layout.json` (`dlg_eq_reset`, `rst_all`, `rst_current`, `rst_cancel`).

### C6. Presets
- **Decision**: Save/Load highlight `master.preset_slot` (none when null). Clicking Mn: Save →
  `preset.save`, then `master.read` (slot byte updates) and close; Load → `preset.recall`
  (recall + link reset), then reset session link groups to none, `master.read`,
  `channel.read_all`, redraw, close. Dialog closing after the action is our choice (the original's
  behaviour cannot be observed without confirming a state-changing dialog).
- **Rationale**: A3 sequence; the read-back shows exactly what the amp now holds (the emulator
  restores the snapshot).

### C7. Preset files and the system file dialog
- **Decision**: add the official Tauri dialog plugin (`tauri-plugin-dialog` 2.x crate and
  `@tauri-apps/plugin-dialog` 2.x npm package; capability permissions `dialog:allow-save` and
  `dialog:allow-open` only). Export: save dialog with filter "Preset (*.dat)", default name
  `octapro-preset.dat` in the documents folder (or the folder used last in the session) →
  `preset.export {path}`. Import: open dialog with the same filter → `preset.import {path}`; the
  engine validates with `parse_dat` before sending anything (invalid → −32009, nothing sent),
  then sends `dat_channel_packets` for CH1..CH10 in order, emitting `event.progress {op:
  "preset.import", done, total}` every 10 packets; the dialog shows "n / total" and the result,
  then the client reads everything again. If a transport error stops the import, the error carries
  `data.sent_count`.
  Harness: the GTK file chooser is driven in the VM (type the absolute path into the name field /
  ctrl+L location field, Enter) with a screenshot. Only if the chooser cannot be driven under Xvfb
  after two attempts, the implementer may add a test-only override `OCTAPRO_FILE_PICK=<path>`
  (read by the shell only when set, like `OCTAPRO_LAYOUT_DUMP`) and records it as a deviation here.
- **Rationale**: native dialogs match the original's workflow (it also opens the system dialog);
  the plugin is the standard Tauri way and builds on all three platforms.
- **Alternatives**: our own HTML file browser (not the system dialog; a lot of code); the `rfd`
  crate directly (the plugin already wraps it with permission scoping).

### C8. Noise gate
- **Decision**: field shows `master.noise_gate_db` with one decimal when the dialog opens (from the
  last master read). Get → `noise_gate.measure` (sends the get packet, then reads the master block,
  returns `threshold_db`) → field. Set → parse; non-number reverts; clamp to −100..0 dB (our
  choice, no vendor range known; documented as not a protocol claim) → `noise_gate.set_threshold`.
  ON/OFF box toggles → `noise_gate.set_enabled` (session-only, default ON as the original shows).
  The caution line stays (own wording "Keep the volume at minimum while measuring").
- **Rationale**: A3; constitution V requires ranges; the engine enforces the same window.

### C9. Session-only settings
- **Decision**: `session = {bridged: false, sensitivity: "6v", gate_on: true}` reset on every
  connect (like 002's EQ bypass/links); their controls carry the tooltip "not read back from the
  amp". Bridge OK with a changed box → `bridge.set` → clear link groups (store) → redraw link row.
- **Rationale**: A4; no readback evidence.

### C10. Route matrix view
- **Decision**: store `view: "eq" | "route"`; Route pill toggles it (only while connected; while
  disconnected the pill still toggles the view, but cell edits are ignored). `views/route-matrix.ts`
  renders the panel from `channels[*].routing.levels` and `master.low_source` (bank per C4). Cell
  editing per spec clarification; confirm → clamp 0..100 → `routing.set {ch, changes: {<name>:
  pct}}` → the reply's `applied.row_hex`/`applied.levels` replace that channel's routing in the
  store. When the low source changes (user or `event.knob`) the IN columns re-render from the other
  bank. Reconnect re-reads (`channel.read_all` carries routing) and redraws an open matrix. Our
  ids: `route_panel`, `rt_hdr_<c>`, `rt_row_<r>`, `rt_cell_<r>_<c>`, `rt_rst`.
- **Rationale**: the engine does the read-modify-write on a fresh read (like the CLI), so the row
  sent is always the amp's current row.

### C11. Layout and fidelity for dialogs
- **Decision**: `layout.json` stays version 3 and gains: dialog/menu/matrix elements with an
  optional `baselines: [<name>]` list (elements without it belong to `connected` and
  `disconnected` as today), `fidelity.baselines` entries for `route` (42), `option_menu` (46),
  `language` (49), `sensitivity` (56), `noise_gate` (59), `fw_version` (62), `sw_version` (65),
  `bridge` (67), `save` (69), `load` (71) and `eq_reset` (from T006), plus `route`/`rst`
  flags (C4). `fidelity.compare` compares only the elements of the requested baseline;
  `visualdiff` gains per-baseline regions (`fidelity.regions[<baseline>]` in `layout.json`, e.g.
  the dialog rectangle and, for `route`, the matrix panel) while the main-window regions stay the
  default. Scenario `dialogs-fidelity` opens each dialog in our app, takes a layout dump and a
  screenshot, and runs both comparisons against the matching baseline. Deliberate differences
  allowed (≤ 6 new): D4 matrix RST inactive (only if C4 says so), D5 Factory Reset/Ukrainian drawn
  disabled (greyed text), D6 Software Version text (ours), D7 our own wording of clipped/typo
  texts (the original clips the bridge and firmware lines); system file dialogs are not compared.
- **Rationale**: reuse of the 002 machinery; per-baseline filtering avoids false failures.

### C12. Scenarios
- **Decision** (contracts/vm-harness.md): original-app `ref-dialogs` (T006); our-app
  `dialog-route` (US1), `dialog-presets` (US2), `dialog-bridge` (US3), `dialog-option` (US4),
  `dialog-eq-reset` (US5), `dialog-files` (US6), `dialogs-fidelity` (US7); `mixer-eq` updated for
  the RST choice. New expectation kinds: helper `routing_rmw` in `builder_packets` (expected packet
  = `build_routing_row(ch, row, changes)` where `row` is the row an `AmpState` seeded like the
  emulator holds after replaying every earlier OUT packet of the log — "expected values from the
  emulator state"), helper `dat_import` (`dat_channel_packets` for every channel of a file copied
  back into the run folder), helpers `bridge_set`, `preset_recall_seq` (the composite sequences),
  and kind `dump_values` (`{dump: "dump-<name>.json", values: {id: text}}` compares displayed texts
  in a snapped layout dump). Expected texts in `dump_values` are derived on the host from
  `AmpState` in an offline test (`tests/test_vm_expected_dialogs.py`) so they cannot drift from the
  emulator.
- **Rationale**: exact packets plus read-back, as asked by the owner.

### C13. Build and run budget
- **Decision**: engine rebuilt once after the engine phase (and again only if the engine changes);
  Tauri rebuilt per dialog phase (incremental, a few minutes after the first cold build); each
  dialog phase runs only its own scenario (plus `mixer-eq` in the EQ-reset phase); `run-all.sh`
  (002 + 003 scenarios) once at the end. Never two heavy jobs at once.

### C14. Rebase onto 002
- **Decision**: another agent polishes 002 visuals concurrently. Task T001 rebases this branch onto
  the latest `002-main-mixer-screen` before any code change; later rebases are done between phases
  when 002 moves (conflicts expected only in `layout.json`, `theme.css`, `views/*.ts`); re-run the
  app gate after each rebase.

### C15. Things recorded as unverified / out of scope
- Hardware behaviour of routing, bridge, presets, sensitivity, noise gate and import is verified
  only against the emulator; recorded as unverified until the owner tries the real amp.
- Out of scope: factory reset (dangerous; restores all settings, no undo — never implemented or
  reachable), firmware upgrade (hidden in the original, separate device mode, dangerous), the
  Ukrainian UI language (settings follow-up), `.sce` files (format unknown), a link dialog (does
  not exist), readback of bridge/sensitivity/gate on-off (no evidence).
