# Research: Main mixer window of the desktop app

**Feature**: 002-main-mixer-screen | **Date**: 2026-12-11

This file is self-contained: the implement agent reads only this folder. Part A copies the facts
from feature 001 and the protocol reference that this feature needs. Part B records the owner's
final decisions. Part C records the planning decisions (Decision / Rationale / Alternatives).
Nothing here is copied from vendor files; the original UI is described in our own words, and all
numbers (positions, colours) are our own measurements and approximations.

---

## Part A — Facts carried over

### A1. What already exists on this branch (from feature 001, commit 50e1315)

| Area | Path | State |
|---|---|---|
| Packet builders | `src/octapro/protocol/packet.py` | Every write of the vendor app, with the vendor ranges and channel-0 guards (A3) |
| Solo macro | `src/octapro/commands/write.py::solo_packets(ch, on)` | Returns `[(ch, packet)]` for the 9 other channels |
| Parsers | `src/octapro/protocol/channel.py` (`ChannelBlock`, `MasterBlock`), `eq.py`, `knob_vol.py`, `packet.parse_keepalive_*` | Complete for what A4 lists as readable |
| Engine (sidecar) | `src/octapro/engine/` (`rpc.py`, `methods.py`, `serialize.py`, `poller.py`) | JSON-RPC 2.0 over stdio, `api_version` 1, methods in A5 |
| Transports | `transport/hid.py` (USB, default), `oshid.py` + `oshid_linux.py` (Linux hidraw, used with the emulator), `fake.py` (in-memory amp), `ble.py` (not used by the app) | |
| Golden transcripts | `tests/golden/engine/*.jsonl` (`>` request / `<` reply lines) | Checked by `tests/test_engine_golden.py` |
| Frozen engine | `app/engine/` (PyInstaller one-dir spec, `build.sh`, `smoke_client.py`, `measure.py`) | 27 MB on disk, first reply ~0.2 s |
| Rust client | `app/crates/engine-client/` | spawn, JSON-RPC client, restart-once, version check, `Coalescer<V>` (latest value wins per key, ≤ 1 send per 33 ms, flush on release), fake engine for tests |
| Rust curve crate | `app/crates/eq-math/` | Used **only** by the Slint prototype |
| Tauri shell + web UI | `app/tauri/` (`src/*.ts`: `engine.ts`, `eq-graph.ts`, `eq-math.ts`, `graph-view.ts`, `layout.ts`, `badge.ts`, `metrics.ts`, `main.ts`, `theme.css`; `tests/*.test.ts` vitest; `src-tauri/src/main.rs` with commands `engine_call`, `eq_set_band_coalesced`, `eq_flush`, `metrics_line`) | EQ-graph prototype in a 1280×800 window |
| Slint prototype | `app/proto-slint/` | To be removed (decision B6) |
| Shared geometry | `app/shared/layout.json` (version 2, 1280×800 prototype layout), `app/shared/golden/eq_curve.json` | Curve golden vectors from `src/octapro/protocol/response.py` (`scripts/gen_eq_golden.py`) |
| VM harness | `app/vm/` | A6 |
| Build-only CI | `.github/workflows/app-build.yml` | ubuntu-22.04, macos-latest, windows-latest; engine + Tauri + Slint build, no tests |

Measured in 001 (Linux VM, software rendering): Tauri prototype bundle 4.6 MB (+ system
WebKitGTK), start to ready 375 ms, idle CPU 0.9 %, 35 fps while dragging, release-to-packet 0 ms,
RSS of the whole tree about 395 MiB. Build of the Tauri app on the host about 10 minutes cold.

### A2. Device and transport facts

- VID `0x8888`, PID `0x1234`; USB HID control transfers on interface 4. Every OUT packet is 256
  bytes: `[e0 a2] [CMD] [00] [ADDR u16 LE] [SUB/selector bytes 6,7] [checksum] [data…]`.
- Channel address `0x00b7 + ch × 0x0100` (CH1 `0x01b7` … CH10 `0x0ab7`; master `0x00b7`).
- A session-open packet is sent automatically on connect by every transport.
- Keepalive every 0.45 s (USB); its reply carries the master volume float `[12:16]` and the
  current low-tier input source byte `[11]` (0 high level, 1 low level, 2 optical, 3 USB audio).
  The engine's poller turns this into `event.knob`.

### A3. Every control of the main window and its protocol (all builders exist)

| Control | Builder | Wire form (example) | Range / notes |
|---|---|---|---|
| Channel fader / gain box | `build_channel_gain(ch, db)` | CMD `0x08`, sub `0x03` @ `0xNNb7`, float32 dB | −60..0 dB (OFF = −60) |
| Main fader / box | `build_write_master_volume(db)` | CMD `0x08` sub `0x0c` @ `0x00b7` | −60..+6 dB |
| Channel mute | `build_mute(ch, on)` | `e0 a2 05 00 b7 06 01 01 9f` (CH6 on) | selector `0x01` |
| Master mute | `build_mute(0, on)` | `e0 a2 05 00 b7 00 0d 01 a5` / `…0d 00 a4` | selector `0x0d`, the only flag allowed at ch 0 |
| Solo | `solo_packets(ch, on)` | 9 × `build_mute(other, on)` in channel order | No device command; the original does not remember earlier mutes |
| Phase | `build_phase(ch, invert)` | `e0 a2 05 00 b7 06 02 01 a0` (CH6 180°) | |
| Speaker type | `build_speaker_type(ch, code)`, `constants.speaker_type_code(name)` | `e0 a2 05 00 b7 03 30 01 cb` (CH3 HF) | code 1..6 = HF, MF, LF, MHF, MLF, FF (menu order) |
| Delay | `build_channel_delay(ch, ms)` | CMD `0x08` sub `0x04` @ `0xNNb7`, float32 ms | 0..20.01 ms; cm/inch converted to ms by the client |
| Delay unit (MS/CM/IN) | `build_delay_unit(code)` | `…b7 00 0b 00 a2` / `0b 01 a3` / `0b 02 a4` | display preference only |
| EQ band (graph, table, slider) | `build_eq_band(ch, band, freq, gain, q)` | CMD `0x0a`, sub `0x08 + band − 1`, freq + gain + Q in one packet | freq 20..20600 Hz, gain ±12 dB (0.1 dB), Q 0.4..20 (0.1) |
| EQ Pass | `build_eq_pass(ch, bypass)` | `e0 a2 05 00 b7 07 07 01 …` | selector `0x07` at the channel address |
| EQ RST (current channel) | `build_eq_reset(ch)` | `e0 a2 05 00 b7 00 07 03 a1` (CH3) | device flattens the bands itself; the "all channels" form (`0xff`) is not used by this feature |
| HPF / LPF | `build_hpf/build_lpf(ch, freq, slope_db_oct, type)` | CMD `0x0a` sub `0x05` / `0x06`, freq + slope code + type | slope code `dB/oct/6 − 1`; type 0 LR, 1 Bessel, 2 Butterworth; 20600 Hz = LPF "OFF" |
| Low source | `build_source_low(code)` | `…b7 00 26 00 bd` (high level) | 0..3 = high level, low level, optical, USB audio |
| High source | `build_source_high(code)` | `…b7 00 0e 00 a5` (BT) / `…0e 01 a6` (USB disk) | |
| Link checkboxes | `build_link(groups)`, `build_link_reset()` | CMD `0x1c` sub `0x21`, 12 u16 bitmasks, lowest channel of a group holds the OR | see A7 for the original's sequence |

Forbidden in this feature (no engine method, no UI path): CMD `0x0a` to channel 0 (it switches
the input source), any channel flag to channel 0 other than master mute (selector `0x01` at
`0x00b7` with byte 7 `0xcc` is the **factory reset**), preset save/recall, routing, bridge,
sensitivity, noise gate, EQ reset of all channels.

### A4. What the amp reports back (readback)

| Value | Source | In engine reply |
|---|---|---|
| Channel gain, delay, HPF/LPF (freq, slope, type), speaker type, 31 EQ bands, mute (block byte 29), phase (byte 30) | `channel.read` (READ_BLOCK) | yes (`ChannelState`) |
| Master volume, active preset slot, noise gate, firmware | `master.read` (CH0 block) | yes (`MasterState`) |
| Master volume + low source, live | keepalive → `event.knob` | yes |
| EQ bypass | not decoded in the block | `eq_bypass: null` |
| Master mute, high source, link groups, bridge, delay unit | not decoded | no |

The CH0 block bytes `[31:94]` hold patterns like `01 00 02 00 04 00 … 80 00` that look like the
channel-group tables, but this is unconfirmed and not used (constitution IV: no protocol claim
without evidence). Readback decoding is a follow-up (plan.md).

The emulator (`scripts/uhid_shim.py`) serves a static replay table and only patches the master
volume after a write; mute/phase/EQ-pass/bridge writes are logged and recognised but do not change
later reads. Its channels have bands at 50 Hz (band 5), 100 Hz (8), 250 Hz (12) and 1600 Hz (20)
at 0 dB, Q 1.0; CH1 has a 4 kHz Linkwitz-Riley 24 dB high-pass. When the app writes a new low
source, the emulator keeps reporting the old one, and the original app's selector snaps back.

### A5. Engine API version 1 as it is (contract in `contracts/engine-api.md`)

Methods: `engine.hello`, `engine.shutdown`, `device.connect {transport, device_index?}` →
`{state, transport, firmware, device_count}`, `device.disconnect`, `device.status`,
`channel.read {ch}`, `master.read`, `eq.set_band`, `eq.set_bypass`, `eq.reset`,
`channel.set_gain`, `channel.set_mute`, `channel.set_phase`, `xover.set_hpf`, `xover.set_lpf`,
`master.set_volume`, `events.subscribe {topics}`. Events `event.connection`, `event.knob`,
`event.log`. Every write accepts `dry_run` and returns `WriteResult {sent, applied, packet_hex}`.
Error codes −32700..−32603 (JSON-RPC) and −32001 NOT_CONNECTED … −32008 BUSY (−32004
OUT_OF_RANGE from builder `ValueError`, −32005 FORBIDDEN). Compatibility rule: additive changes
(new method, new optional param, new result field) keep `api_version` 1.

### A6. VM harness facts (from 001; contract in `contracts/vm-harness.md`)

- A local QEMU VM (Debian 13) already holds the emulator, wine and the original vendor app; the
  harness is a thin wrapper (`app/vm/vm.sh start|stop|status`, `sync.sh`, `push-artifacts.sh`,
  `run-scenario.sh <name>`, `run-all.sh`, `act.sh`, `check.sh`, `doctor.sh`, `measure.sh`,
  `assert_untracked.sh`). Configuration only by environment (`OCTAPRO_VM_DIR`,
  `OCTAPRO_VM_SSH_CONFIG`, `OCTAPRO_VM_HOST`, …); the VM folder is local-only and never
  committed.
- **Builds run on the host** with user-space toolchains (`app/vm/build.sh engine|tauri`); built
  artefacts are copied into the guest with tar over ssh (`push-artifacts.sh`). Nothing is
  compiled and no toolchain is installed in the VM.
- Scenario run: Xvfb `:99` 1600×1000×24, the emulator started as root in the guest with
  `--ms-timestamps` and its log under the run folder, `chmod 666 /dev/hidraw*`, then
  `app/vm/scenarios/<name>.sh`; `act.sh "<label>" <shot> -- <xdotool args>` writes `### <label>`
  into the emulator log, runs xdotool, waits, screenshots the root window to `NN-<shot>.png`.
  Output to the git-ignored `app/vm/out/<run_id>/<scenario>/` (screenshots, `steps.jsonl`,
  `shim.log`, `packets.txt`, `summary.json`). `check_packets.py` runs
  `scripts/diff_app_capture.py` on the log (fails on MISMATCH / NO-BUILDER) and the scenario's
  `<name>.expect.json` (kinds today: `last_eq_band`, `addr_for_ch`, `absent_addr`;
  logic in `app/vm/packetcheck.py`, tests in `tests/test_vm_packetcheck.py`).
- Helpers: `geom.py` (pixel coordinates from `layout.json`), `pixel.py` (stdlib PNG pixel reader),
  `curvecheck.py` (samples the drawn curve), `procstat.py`, `wm_close.py` (sends
  `WM_DELETE_WINDOW`), `termwin.sh`.
- Gotchas: no window manager in the guest (windows are undecorated and placed with
  `xdotool windowmove`; keyboard focus via `xdotool windowfocus`; the first click after launch
  may be dropped, so scenarios spend it on an inert spot); never pre-create the emulator log under
  `/tmp`; Tauri under Xvfb needs `WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`;
  mouse-first scenarios (keyboard focus is flaky; typing into a focused field works after a
  click). The original app must be clicked on its connection button once to connect; it shows a
  grey "uploading data" tips window that stays under the emulator until closed.
- Never run the emulator on the host. Another unrelated QEMU VM runs on the host; never touch it.
  The 4-core host runs one heavy job at a time.
- The original app's reference screenshots (`app/vm/out/ui-reference/<run_id>/`, local-only,
  proprietary, never committed) were captured by scenario `ref-original` on 2026-12-10 in the 001
  working copy; the window sits at offset (200, 150) of the 1600×1000 screen. Baselines for this
  feature: step `15-eq-band-selected.png` (connected, CH1, band 1 selected) and `01-launch.png`
  (disconnected). They are not in this worktree's git-ignored folder: the harness reads them from
  `OCTAPRO_UI_REF` (a local directory) or re-runs `ref-original` (decision C12).

### A7. The original main window, described in words (our measurements)

Window 1200 × 700, frameless, dark navy. Coordinates below are relative to the window's top-left
corner, measured by eye from the reference screenshots (±2 px); task T010 re-measures them with
the crop helper before any UI work and records the final numbers in `app/shared/layout.json`.

**Colours (our approximations)**: window background `#002b56`, panel header `#005695`, panel
body `#023d67`, data area (plot, table cells) almost black `#000c1a`, selection / active bright
blue `#1997ff`, connected button teal-green `#2d9279`, disconnected button dark red `#791d1a`,
neutral/inactive buttons mid grey `#747474` (CH buttons not selected: light grey with dark text),
labels light grey `#c8d0d8`, 0 dB line warm yellow, Q arrows green `#3ddc84`.

**Top bar (y 0..58)**
- Logo mark and product name in light italic script plus the model number, x 15..170, y 20..45
  (we draw our own neutral mark and plain text "OctaPro 8.2").
- Round window buttons (minimise, maximise, close) at x ≈ 1100..1190, y ≈ 3..25 (not built;
  that area shows our status text, decision C3).
- Route pill toggle x 958, y 2, 124 × 21.
- Connection button x 210, y 26, 127 × 24: "Disconnect" on dark red / "Connected" on teal-green,
  white text.
- Device drop-down x 345, y 26, 97 × 24 ("USB1").
- High source: round indicator centre (509, 41), label "High Source", drop-down x 608, y 28,
  87 × 22 ("Bluetooth" / "USB disk"). Low source: indicator centre (712, 41), label "Low Source",
  drop-down x 801, y 28, 126 × 22 ("High Level", "Low Level", "Opt", "USB"). The indicator of the
  active tier is lit blue, the other grey.
- Buttons Option x 936, Bridge x 1018, Save x 1083, Call x 1142, all y 28, height 23, widths about
  72 / 59 / 57 / 54.

**EQ section (x 8..1026, y 60..458)**, rounded panel with a blue border
- Plot area x 47..981, y 69..224 (934 × 155, about 6 : 1). Gain labels every 3 dB in the left
  margin, 0 dB line yellow; log frequency axis with the 20 Hz mark about 75 px inside the left edge
  and 20 kHz about 42 px inside the right edge (visible range about 10.6 Hz .. 28.5 kHz); labels
  20 Hz, 50 Hz, 100 Hz, 200 Hz, 300 Hz, 500 Hz, 1 kHz, 2 kHz, 3 kHz, 5 kHz, 10 kHz, 20 kHz under
  the axis; denser 1-2-5 style vertical grid.
- Band numerals 1..31 in white at (band frequency, band gain); selected numeral blue with two
  green outward arrows at the band's bandwidth ends (about 80 px each side at Q 1.0, 65 px at Q
  4.3); caption "F:20.0Hz. G:0.0dB. Q:4.3" at the plot's top-left; letters "H" and "L" near the
  0 dB line at the HPF and LPF corner frequencies.
- Curve: one thin line per shown channel, per-channel colours (CH1 warm yellow, CH2 green, CH3
  teal, CH4 blue, CH5 purple, CH6 magenta, CH7 red, CH8 orange, CH9 and CH10 further distinct
  colours), including the HPF/LPF roll-off.
- "EQ Pass" overlay: huge semi-transparent grey-blue letters across the plot while bypass is on.
- Channel list: "CH1".."CH10" stacked at x ≈ 987..1020, y 74 + 16 × (n − 1) (pitch 16); a ticked
  channel gets a filled label in its curve colour and its curve is drawn.
- PEQ button x 11, y 246, 36 × 28 (dark); thin separator line to its right.
- Table rows: "Num" (y ≈ 291), "Q" (y ≈ 310), "Gain" (y ≈ 332); 31 columns, band 01 centre x 62,
  pitch 31 (band 31 centre x 993); cells about 29 × 16, selected band's Q cell blue.
- Pass button x 11, y 353, 36 × 23 (blue when on); RST x 11, y 385, 36 × 23.
- 31 vertical gain sliders, knob centres on the column centres, track y ≈ 355..415; selected
  band's knob blue, others grey.
- "Freq" row y ≈ 438 with each band's centre frequency (cells clipped for 4–5 digit values).

**HPF / LPF panels**: HPF x 1032, y 59, 160 × 196; LPF x 1032, y 260, 160 × 195. Each: title
"HPF:"/"LPF:" top-left, "Type" label, drop-down x +32, y +51, 88 × 18 with ◀ (x +11) and ▶
(x +134) step buttons; "Freq" label, horizontal slider x +16..+78 at y +112, value box x +93,
y +104, 50 × 16 showing e.g. "4000.0Hz" or "OFF"; "Slope:" label, drop-down y +156 with step
buttons. HPF "OFF" at the slider's left end, LPF "OFF" at its right end.

**Channel strip row (x 8..955, y 462..695)**
- Main column: "Main" label (47, 476), fader centre x 45, track y 490..610 with tick labels
  6 / 0 / −20 / −40 / OFF on both sides, speaker icon (48, 632), value box x 22, y 647, 48 × 20
  ("0.0dB").
- Ten channel columns, pitch 88, CH1 column left edge x 95: CH button x 95 + 88(n−1), y 470,
  66 × 23 (selected bright blue, others grey); speaker-type drop-down y 496, 66 × 22; fader centre
  x 129 + 88(n−1), track y 530..610 (0 at the top, OFF at the bottom; tick labels 0 / −20 / −40 /
  OFF both sides); speaker icon (113 + 88(n−1), 632) and "S" (146 + 88(n−1), 632); gain box
  x 95 + 88(n−1), y 647, 39 × 20; phase box x 136 + 88(n−1), y 647, 25 × 20 ("0°" / "180°", blue
  when 180); link checkbox (105 + 88(n−1), 684) with the channel name to its right; "Link>>"
  label at (16, 676).
- Muted speaker icon: blue with a small cross.

**Car / delay panel (x 960..1197, y 462..695)**: three checkboxes MS (972, 478), CM (1055, 478),
IN (1140, 478) with labels, exactly one ticked; a top-view car outline centred around (1077, 590);
ten round markers in two columns: left markers x ≈ 1041 (top) / 1019 (others), right markers
x ≈ 1119 (top) / 1137 (others), rows y ≈ 516, 560, 595, 626, 672; each with a numeric value next
to it (left values x ≈ 989..1027, right values x ≈ 1146..1185); the selected marker is blue. Values
show 3 decimals in ms and 2 in cm and inch.

**Interaction facts seen in the original (2026-12-09 differential session and the walk)**
- The top-left car marker is FL and writes CH1's delay (typing 1.5 in CM mode sent
  `build_channel_delay(1, 0.0441)` = 1.5 / 34.0 ms). The mapping of the other nine markers was
  not captured (task T011 captures it).
- Ticking CH2 with CH1 selected sent CH2's EQ-pass packet (copy of CH1's pass state) then the link
  table with entry 1 = `0x0003`; ticking CH3 next sent CH3's EQ-pass then entry 1 = `0x0007`;
  unticking CH3 sent entry 1 = `0x0003`; unticking CH2 sent the identity table. A phase toggle on
  linked CH1 sent only CH1's packet; a fader drag on linked CH1 sent only CH1's.
- Main mute on/off sent `…0d 01 a5` / `…0d 00 a4`.
- Solo on CH1 sent nine mute packets (CH2..CH10); solo off nine unmutes.
- The original's EQ sliders and faders under emulation only sent on keyboard arrows; dragging them
  did not send (an emulation artefact). Our app sends on drag (coalesced).
- Speaker type CH5 → MHF then MLF sent `build_speaker_type(5, 4)` then `(5, 5)`.
- MS/CM/IN ticks sent the delay-unit packet; the boxes behave as one exclusive choice.

---

## Part B — Owner decisions (final, 2026-12-11)

1. **Goal**: a usable desktop app (Linux tested; macOS/Windows build-only) whose main window copies
   the original app's main window: same layout, dark blue/green skin, workflow; our own redrawn
   assets. Fast and small.
2. **UI technology**: web UI in Tauri 2 (decided 2026-12-11 from the decision report). Engine: the
   existing Python sidecar (JSON-RPC over stdio), extended as needed; every write keeps using the
   existing builders (byte-identical packets, `dry_run` flag, versioned `contracts/engine-api.md`,
   golden transcripts).
3. **Scope**: everything visible and operable in the original main window that PROTOCOL.md / the
   CLI support: top bar (connect, device selector, high/low source; Route/Option/Bridge/Save/Call
   as disabled buttons), the EQ graph, Num/Q/Gain/Freq table, sliders, Pass, RST, HPF/LPF panels,
   CH1–CH10 strips (speaker type, fader, mute, solo, gain box, phase, link checkboxes), Main fader
   and master mute, MS/CM/IN and the car panel. Anything the protocol does not cover is out of
   scope.
4. **Fidelity**: same layout, skin and workflow; measured against the original's reference
   screenshots with a documented tolerance at the original window size; redrawn assets.
5. **Testing**: Linux only, in the QEMU VM against the emulator, screenshots after every scripted
   step, reusing the 001 harness (scenarios, geometry/pixel helpers, packet diff). Dialogs in the
   original app that change device state are never confirmed. Builds on the host; the VM only runs
   the emulator, wine and built binaries; no toolchains in the VM; the other VM on the host is not
   ours.
6. **Cleanup**: remove the Slint prototype (code, CI job, scenarios, docs mentions); keep the
   decision report as history.
7. **No pushes**: nothing is pushed or merged until the owner has a usable app and has seen the VM
   run with screenshots. The constitution and CLAUDE.md's Autoflow section are not edited.
8. **Follow-ups (plan.md only)**: dialogs (Route matrix, Option, Bridge, Save/Call presets, link
   dialog), settings, BLE (v2), installers/signing, Windows/macOS HID transport and testing,
   packaging polish.

The constitution amendment 1.1.0 (local branch, treated as in force) adds: the app gate
(`cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace` in
`app/`; `npm ci && npm run typecheck && npm test` in each npm project under `app/`), the build-only
CI matrix, Linux-only tests, and a VM end-to-end run with screenshots before merge.

---

## Part C — Planning decisions

### C1. Window size and coordinate system
- **Decision**: the Tauri window's inner size is exactly 1200 × 700 logical pixels, not
  resizable; every element is absolutely positioned in that coordinate system using the numbers of
  A7 (via `app/shared/layout.json` version 3). The 001 scale factor (×1.0667 to 1280 wide) and the
  001 status line are dropped.
- **Rationale**: the fidelity check compares positions 1:1 with the original (tolerance 4 px); in
  the guest there is no window manager, so the window is undecorated and its content starts at the
  screenshot origin after `xdotool windowmove 0 0`.
- **Alternatives**: keep 1280 × 800 (needs a scale in every comparison, and the owner asked for the
  original's size); a resizable layout (later feature).

### C2. UI structure (web, no framework)
- **Decision**: Vite + TypeScript, no UI framework. One `MixerStore` (plain TS, pure reducer:
  `apply(state, action) → state`) holds the mixer state (data-model.md); views are small modules
  that render DOM (absolutely positioned elements, CSS from one `theme.css`) or canvas (EQ graph
  only) and dispatch actions; a `Writer` module maps actions to engine calls (direct or coalesced).
  Modules: `store.ts`, `writer.ts`, `format.ts` (number formats, unit conversions, clamping),
  `scales.ts` (fader dB↔px, log slider Hz↔px), `views/topbar.ts`, `views/eq-graph.ts` (evolves the
  001 `graph-view.ts`), `views/eq-table.ts`, `views/eq-sliders.ts`, `views/xover.ts`,
  `views/strips.ts`, `views/main-strip.ts`, `views/link-row.ts`, `views/car.ts`, `views/assets.ts`
  (inline SVG drawings), `layout-dump.ts`.
- **Rationale**: ~60 controls of ordinary form UI; a pure store is unit-testable with vitest; no
  framework keeps the bundle small (owner goal "small") and matches the 001 prototype.
- **Alternatives**: a UI framework (extra weight and a second paradigm for one window); canvas for
  everything (harder hit-testing and text input).

### C3. Window chrome and status text
- **Decision**: keep the OS window decorations on desktops (no custom minimise/maximise/close);
  the original's window-button area (x 1100..1196, y 2..26) shows a short status text (engine
  version, last error, "dry run" note) in small grey letters; full text in its tooltip. Listed as
  deliberate difference D1 in the UI contract.
- **Rationale**: custom window buttons need platform-specific code (drag regions, snapping) for no
  user value; a status line elsewhere would change the original layout.

### C4. Engine API additions (api_version stays 1, additive)
- **Decision**: new methods, each with `dry_run` and a golden transcript:
  `channel.read_all {}` → `{channels: ChannelState[10]}` (ten READ_BLOCKs in one request, faster
  start), `channel.set_delay {ch, ms}` (`build_channel_delay`), `channel.set_speaker_type {ch,
  type: "hf"|"mf"|"lf"|"mhf"|"mlf"|"ff"}` (`build_speaker_type` + `speaker_type_code`),
  `channel.solo {ch, on}` (`solo_packets`; result adds `packets_hex: [9]`, `packet_hex` = last),
  `master.set_mute {on}` (`build_mute(0, on)`), `source.set_low {source: "high_level"|
  "low_level"|"optical"|"usb_audio"}` (`build_source_low`), `source.set_high {source:
  "bluetooth"|"usb_disk"}` (`build_source_high`), `link.set {groups: int[][]}` (`build_link`;
  `[]` = `build_link_reset()`), `delay.set_unit {unit: "ms"|"cm"|"inch"}` (`build_delay_unit`).
  `engine.hello.methods` lists them. No method for factory reset, presets, routing, bridge,
  sensitivity, noise gate or EQ reset of all channels.
- **Rationale**: the contract's compatibility rule allows additive methods without a version
  bump; each maps to exactly one existing builder (constitution IV/V, FR-023).
- **Alternatives**: a generic "send packet" method (would bypass the safety rules; rejected);
  solo as ten client calls to `channel.set_mute` (works, but one request keeps the macro atomic
  and identical to the CLI helper).

### C5. Fake transport stays consistent
- **Decision**: `transport/fake.py` patches its stored blocks for delay and speaker type too (mute,
  phase, gain, EQ, HPF/LPF, master already), and accepts (ignores) the global writes (sources,
  delay unit, link, master mute). Golden transcripts run against it.
- **Rationale**: golden tests and off-VM UI development read back what was written.

### C6. Generic coalescing writer
- **Decision**: generalise the engine-client coalescer from `eq.set_band` to any write with a key:
  Tauri commands `write_coalesced(method, key, params)` and `write_flush(method, key)`; keys
  `eq:<ch>:<band>`, `gain:<ch>`, `master`, `delay:<ch>`, `hpf:<ch>`, `lpf:<ch>`. Rate ≤ 1 send per
  33 ms per key, the final value always flushed on pointer-up / Enter / focus-out. `eq_set_band_
  coalesced` and `eq_flush` are replaced (callers updated). Non-drag writes (mute, phase, solo,
  speaker type, sources, link, unit, pass, RST) go through `engine_call` directly.
- **Rationale**: faders and filter sliders need the same throttling as band drags (FR-019).

### C7. Disconnected state and reconnect
- **Decision**: the store has `connection: "disconnected" | "connecting" | "connected"` and
  `user_disconnected: bool`. Views ignore input unless connected. The shell retries
  `device.connect` every 2 s while disconnected and not `user_disconnected`; after every successful
  connect: `events.subscribe {topics: ["knob","connection"]}`, `master.read`, `channel.read_all`,
  then a full redraw. Pending coalesced values are dropped on disconnect (no replay).
  **Superseded by feature 007 (R5):** values pending at a link loss are kept as `waiting` for 60 s
  and replayed once after the reconnect reads; only a user disconnect drops them. Retry delays are
  per transport (USB 2 s, Bluetooth 1/2/4/8/15 s) and the read is progressive.
- **Rationale**: spec clarifications 1–3 and FR-025.

### C8. Session-only states
- **Decision**: EQ bypass (per channel), master mute, high source, link groups and delay unit start
  at the original's defaults (off, off, Bluetooth, none, MS) after each connect and follow the
  user's changes in the session; their controls carry a tooltip "not read back from the amp". A
  `null` `eq_bypass` from the engine is treated as "unknown → off".
- **Rationale**: A4; no protocol claim without evidence.

### C9. Car panel mapping and inch factor
- **Decision**: the marker → channel mapping and the inch factor live in `layout.json`
  (`car.markers[]` with `ch`, `marker` and `value` rectangles; `car.inch_per_ms`). Task T011 first
  runs a new original-app scenario `ref-delay-map` (VM, wine, emulator) that types a distinct value
  into each of the ten value fields of the original (MS unit, then one value in IN unit) and
  reads the emulator log to record which channel each field writes and the ms value sent for the
  inch entry. Typing a delay is not a dialog and only changes the emulated amp's state. Working
  default until then: left column top→bottom CH1, CH3, CH5, CH7, CH9; right column CH2, CH4, CH6,
  CH8, CH10; `inch_per_ms = 34.0 / 2.54 = 13.386`; cm per ms = 34.0 (captured).
- **Rationale**: only CH1's marker is known (A7); the rest must come from evidence.
- **Evidence (T011, 2026-12-11, scenario `ref-delay-map`, original app under wine, emulator
  only, run 20261211T153652Z)**: typing `k/10` into the value field of marker k (CM unit, so
  ms = k/10/34.0) produced `CMD 0x08 sub 0x04` writes at the address of channel k for every
  k = 1..10 (log lines e.g. `CH3 DELAY -> 0.009 ms`, floats 0.002941 .. 0.029412 ms); typing 1 in
  the IN unit into marker 1 produced 0.0747 ms, i.e. `inch_per_ms` = 13.3858 = 34.0 / 2.54. So
  the working default (marker k = CH k as numbered in `layout.json`, left column CH1/3/5/7/9,
  right column CH2/4/6/8/10) is **confirmed**. Gotcha for the harness: the original needs a
  single click on a marker's value field (selects its channel) before the double-click that
  opens the editor; then ctrl+a, type, Enter.

### C10. Link behaviour

> Superseded in part by feature 004 (specs/004-ui-behaviour-fixes): link semantics (leader entry, dissolve rules, mirrored gain delta), linear filter sliders, 19.6 Hz HPF OFF, wheel and arrow steps of 0.1.
- **Decision**: the store keeps `groups: number[][]`. Ticking channel m while channel s is selected
  adds m to s's group (creating it if needed; m leaves any other group first); unticking removes m
  (a group of one disappears). On tick the writer first sends `eq.set_bypass(m, bypass[s])`, then
  `link.set(groups)`; on untick only `link.set(groups)`. The selected channel's own checkbox shows
  ticked (as in the original) and cannot be unticked. Edits are not mirrored to group members.
- **Rationale**: reproduces the captured sequence (A7); device-side propagation is unverified.

### C11. Fader and slider scales

> Superseded in part by feature 004 (specs/004-ui-behaviour-fixes): link semantics (leader entry, dissolve rules, mirrored gain delta), linear filter sliders, 19.6 Hz HPF OFF, wheel and arrow steps of 0.1.
- **Decision**: channel faders linear in dB over the track (0 dB top, −60 = OFF bottom); Main fader
  linear from +6 (top) to −60 (bottom); EQ band sliders linear ±12 dB; HPF/LPF frequency sliders
  logarithmic 20..20600 Hz. Value boxes: channel gain 1 decimal ("-7.0"), Main "6.0dB", filter box
  "4000.0Hz" or "OFF", delays 3/2 decimals by unit, EQ table Q and gain 1 decimal, Freq as in the
  original (one decimal below 1000 Hz, integer above). Snapping: gain 0.1 dB, Q 0.1, frequency
  1 Hz (0.1 Hz below 100 Hz). The ◀ ▶ step buttons of the type and slope drop-downs stop at the
  first/last entry (no wrap; the original's behaviour at the ends was not observed, this is our
  choice).
- **Rationale**: tick spacing in the reference is close to linear in dB; formats copy the
  original's look.

### C12. Fidelity comparison (FR-027, SC-006)
- **Decision**: `layout.json` lists every compared element with its **reference** rectangle (from
  A7, re-measured in T010) and a tolerance (default 4 px). The app, when started with
  `OCTAPRO_LAYOUT_DUMP=<file>`, writes the bounding rectangle of every element that carries a
  `data-layout="<id>"` attribute (and of canvas-drawn items such as the plot rect, numerals of
  bands 1 and 31, the H/L markers) as JSON after the first full draw. `app/vm/fidelity.py` (stdlib
  only, pure logic offline-tested) compares dump vs reference, writes `fidelity.json` and a
  Markdown table, and fails when an element outside the deliberate-difference list is off by more
  than its tolerance. For the owner it also composes a side-by-side and a 50 % blend image of our
  screenshot and the reference window crop (local-only output under `app/vm/out/`, never
  committed); the reference directory comes from `OCTAPRO_UI_REF` (or the newest
  `app/vm/out/ui-reference/<run_id>/` that contains the baseline files).
- **Rationale**: geometric comparison of named rectangles is deterministic and pixel-exact;
  image comparison would fail on fonts and our redrawn assets.
- **Alternatives**: automatic edge detection in both screenshots (fragile); manual inspection only
  (not measurable).

### C13. Crop helper for measuring the reference
- **Decision**: `app/vm/crop.py <png> x y w h --scale N --out <png>` (stdlib PNG read/write,
  nearest-neighbour zoom) produces local zoomed crops of the reference for re-measuring A7 and for
  comparing details; outputs go only under `app/vm/out/` (git-ignored). `assert_untracked.sh`
  keeps guarding the folder.

### C14. Scenarios (new and changed)
- **Decision**: one scenario per user story, each with an `.expect.json`:
  `mixer-connect` (US1: start, connected, all values drawn; unplug emulator → red, ignored input;
  replug → green and re-read; user disconnect → no retry; reconnect by click), `mixer-strips`
  (US2), `mixer-eq` (US3, replaces `eq-web`), `mixer-xover` (US4), `mixer-source-delay` (US5),
  `mixer-link` (US6), `mixer-fidelity` (US7: baseline screenshot + layout dump + fidelity
  comparison, disconnected and connected), `metrics-app` (replaces `metrics-web`: start to ready,
  idle CPU, drag fps, release-to-packet, bundle size). `shell-connect` is folded into
  `mixer-connect`. `smoke-cli`, `engine-linux`, `harness-selftest` stay; `ref-original` stays;
  new `ref-delay-map` (C9). `run-all.sh` runs every our-app scenario and writes `summary.md` with
  links to every screenshot.
- **New expectation kind**: `builder_packets` — a list of `{builder, args}` (for example
  `{"builder": "build_mute", "args": [3, true]}` or `{"helper": "solo_packets", "args": [3,
  true]}`); `packetcheck.py` builds the expected bytes on the host with the project's builders and
  requires them to appear in the emulator log in the listed order (other packets such as
  keepalives and reads may be interleaved). Plus `count_cmd` (`{cmd, addr, selector?, max}`) to
  check the 33 ms rate limit and `absent_addr` reuse for channel-0 safety in every scenario.
- **Rationale**: exact packet checks for every control, built by the same builders as the CLI.

### C15. Slint removal (B6)
- **Decision**: delete `app/proto-slint/` and `app/crates/eq-math/` (used only by the Slint
  prototype; the web UI has its own `eq-math.ts` tested against the same golden file); remove them
  from `app/Cargo.toml` and regenerate `app/Cargo.lock`; remove the Slint steps and artefact paths
  from `.github/workflows/app-build.yml` and the assertion in `tests/test_app_build_workflow.py`;
  delete `app/vm/scenarios/eq-slint.sh`, `metrics-slint.sh`; remove the `slint` target from
  `app/vm/build.sh`, `measure.sh`, `push-artifacts.sh`, `run-all.sh`; remove Slint mentions from
  `app/README.md`, `CLAUDE.md` (Project Layout only) and `app/vm/scenarios/eq-common.sh`
  comments; drop the Slint system libraries from `doctor.sh`'s checks. Keep
  `specs/001-desktop-app-foundation/` (decision report included) and `app/vm/report.py` with its
  test unchanged as history.
- **Rationale**: owner decision; less to build in CI and on the host.

### C16. Assets
- **Decision**: all artwork is inline SVG written by hand in `views/assets.ts`: a neutral round
  "OP" logo mark and the plain text "OctaPro 8.2" in an italic system font; a simple top-view car
  (rounded rectangle body, windscreen, four wheels) in grey; round markers; speaker icon (cone +
  arcs) and muted variant (cone + cross); ◀ ▶ triangles; check boxes drawn with CSS. No image file
  from the vendor app or traced from the screenshots. App icons stay the 001 ones (drawn by us).
- **Rationale**: constitution I and FR-003.

### C17. Performance and size targets
- **Decision**: keep 001's measured pipeline: one canvas for the graph, DOM for the rest; redraw
  the graph with `requestAnimationFrame` only when state changed; store updates are synchronous
  and cheap. `metrics-app` reports `start_to_ready_ms` (window shown → all ten channels drawn),
  `cpu_idle_pct`, `fps_drag`, `release_to_packet_ms`, `bundle_bytes` (deb + engine dir) against
  SC-003..SC-005.

### C18. Things recorded as unverified / out of scope
- Not in the protocol knowledge, so out of scope: the PEQ/GEQ switch (GEQ behaviour unknown), the
  meaning of the Route pill beyond opening the matrix, readback of EQ bypass / master mute / high
  source / links / bridge / delay unit, the device side of linked editing.
- Hardware behaviour of every control is unverified until the owner tries the app on the real amp.
- macOS and Windows: built by CI only; the Windows engine cannot reach an amp until the Windows
  HID transport follow-up exists.
