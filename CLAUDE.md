# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Purpose

Reverse-engineering research **and** a working Python CLI (`octaproctl`) for the **Audiobeat OctaPro 8.2 / SP601 Car DSP Amplifier** (OEM: Guangzhou Nisson / Sennuopu HIFI-X12).

Work here is:
- Analyzing USB packet captures (`.pcapng`) with Wireshark/tshark to discover new commands
- Maintaining and extending the `octaproctl` Python CLI that talks to the device via `pyusb`
  (libusb)
- Documenting protocol findings in the `.md` files

## Toolchain

- **Package manager / venv:** `uv` — use `uv run <cmd>` for everything; never activate the venv manually
- **Python:** 3.15 (`.python-version`; ruff target stays py313 for the VM guest, see pyproject)
- **Build:** `hatchling` + `hatch-vcs` — version is derived from git tags
- **Lint:** `uv run ruff check src tests` (line-length 100)
- **Types:** `uv run mypy src`
- **Tests:** `uv run pytest` — all offline (no device needed)
- **All three must be clean before committing**

## Project Layout

```
src/octapro/
  cli.py               typer app — octaproctl binary
  config.py            transport config (USB/BLE selection, JSON, per-OS path)
  logging.py           Rich console + JSONL research log + warn_unknown()
  errors.py            DeviceNotFound, TransportTimeout, ParseError, ChecksumMismatch
  protocol/
    constants.py       VID/PID, CMD codes, slope codes, EQ band table
    packet.py          all OUT builders (read/write/routing/link/…), compute_checksum
    channel.py         242-byte READ_BLOCK response decoder
    dat.py             US002 .dat preset parser (10 × 238-byte blocks; block
                       fully decoded — routing[0:30], gain[30:34], delay[34:38],
                       HPF/LPF freq+slope+type, speaker type[51], EQ[52:238])
    eq.py              31-band × 6-byte EQ block parser
    routing.py         legacy routing parser (use packet.routing_levels instead)
    knob_vol.py        keepalive-echo parser (remote-knob volume + input source)
    gain.py            byte ↔ dB, mute=0x80
  engine/              sidecar for the desktop app (`octapro-engine`, `python -m octapro.engine`):
    rpc.py             JSON-RPC 2.0 line framing, error codes
    methods.py         EngineCore: method table (every write uses an existing builder; incl.
                       channel.read_all/set_delay/set_speaker_type/solo, master.set_mute,
                       source.set_low/high, link.set, delay.set_unit; feature 003: routing.set,
                       bridge.set, preset.save/recall/export/import, sensitivity.set,
                       noise_gate.measure/set_threshold/set_enabled, eq.reset {ch}|{all})
    serialize.py       decoded blocks -> JSON shapes
    poller.py          thread-free heartbeat + `event.knob` (USB: a515 keepalive; BLE: master
                       READ_BLOCK); driven by the scheduler (api 2)
    scheduler.py       priority job scheduler (P0 writes .. P3 heartbeat), cancel, fail_all
    linkhealth.py      RTT classes, link level, adaptive timeouts, loss rules, LinkLog
  protocol/response.py reference EQ response curve (RBJ peaking + the original app's HP/LP drawing model), golden-file source
  transport/
    __init__.py        open_transport() factory — USB/BLE/HID selection via config.resolve_transport()
    oshid.py           HidLayerTransport (`--transport hid`): OS HID layer, injectable backend
    oshid_linux.py     Linux hidraw backend (write + HIDIOCGINPUT); what the uhid emulator exposes
    fake.py            in-memory fake amp (`fake` transport; engine tests and UI development)
    amp_state.py       AmpState: stateful device-free amp model (applies every OUT builder, serves
                       READ_BLOCK/keepalive); shared by fake.py and scripts/uhid_shim.py
    base.py             Transport Protocol + KeepaliveMixin (shared lock/keepalive-thread)
    hid.py              HidTransport (pyusb, interface 4): open incl. session-open,
                        transact = SET_REPORT+GET_REPORT pair (lock-protected), keepalive thread
    ble.py               BleTransport (bleak, lazy import): AE00 GATT bridge, asyncio
                        loop on a background thread, transact() reassembles AE02 notifications
    ble_frame.py         pure (no bleak) BLE helpers: sans-io Reassembler, expected_reply (read vs
                        write), channel trailer check, synthetic ACK
    linksim.py           link simulator: LinkProfile, VirtualClock, LatencyTransport, `ble-sim`
  commands/
    info.py            handshake + firmware banner
    read.py            read channel(s), decoded table output
    dump.py            raw hex + annotated hex of a block
    dat.py             preset show <file>
    preset_io.py       preset import / preset export (full US002 round-trip)
    monitor.py         live poll loop, diff highlight
    probe.py           raw packet sender (--commit gate)
    write.py           all `write <param>` commands (hpf/lpf/gain/eq/routing/bridge/…;
                       dry-run default)
    decode_pcap.py     offline pcapng decode (tshark required)
    ble.py             ble scan / ble connect (bleak, lazy import)
    config_cmd.py      config show / path / set-transport
tests/
  test_packet.py       checksum, packet builders
  test_channel.py      242-byte block decoder
  test_dat.py          real dsp_m2.dat parse (asserts CH7/8 LPF≈80Hz, CH5/6 LPF≈3500Hz)
  test_eq.py           31-band EQ parser
  test_gain.py         byte↔dB roundtrip incl. mute
  test_ble_frame.py    BLE reassembly/normalization, offline (no bleak import)
  test_config.py       config load/save, transport-resolution precedence
  test_transport_factory.py   open_transport() selection, no device/bleak needed
  test_engine_*.py     engine rpc/methods/poller/golden transcripts (tests/golden/engine/*.jsonl),
                       smoke client, measure
  test_transport_oshid*.py, test_transport_fake.py   HID-layer and fake transports
  test_amp_state.py, test_uhid_shim_state.py   stateful amp model round trips; shim served from it
  test_response_curve.py     curve maths vs RBJ/Butterworth/LR/Bessel facts
  test_vm_*.py, test_app_build_workflow.py   harness helpers and the build-only CI workflow
  test_engine_dialogs.py   dialog engine methods (routing/bridge/preset/sensitivity/noise-gate)
  test_layout_json.py, test_tauri_capabilities.py   layout.json schema; Tauri capability list
  test_preset_io.py, test_write_guard.py   .dat import/export; refused/dangerous writes
app/ci/                release helpers: collect_release.py (platform-tagged file names), pack_engine.py
                       (deterministic engine zip embedded in the Windows exe)
app/                   desktop app (features 001-003; see app/README.md and specs/): engine/
                       (PyInstaller spec incl. bleak, smoke client), crates/engine-client (JSON-RPC client,
                       reply-driven keyed write coalescing, engine api 2), tauri/ (web UI + Rust shell:
                       src/{store,writer,connection,connui,link,format,scales,layout}.ts (link.ts = indicator formatter, connui.ts = connection UX tables), src/views/*.ts =
                       one file per window region, tests/ with vitest + happy-dom;
                       views/dialogs/ = host.ts (one modal at a time), modal.ts (shared frame),
                       menu.ts (Option/Language menus) + one file per dialog (presets, bridge,
                       option-menu, sensitivity, noise-gate, versions, eq-reset, connection);
                       views/link-status.ts (indicator), views/pending.ts (pending/failed marks);
                       views/route-matrix.ts, route.ts, files.ts (system file dialogs)),
                       shared/ (layout.json v3 geometry and colours, golden/), vm/ (QEMU
                       harness: scenarios mixer-*, geom.py, packetcheck.py, expected_values.py,
                       fidelity.py, crop.py, delaymap.py, runsummary.py, routemap.py;
                       scenarios dialog-* and dialogs-fidelity)
.github/workflows/app-build.yml   build-only matrix (ubuntu, macOS, Windows): engine + Tauri app
.github/workflows/app-release.yml `app-v*` tag: same matrix, publishes one GitHub Release with installers
```

Research scripts live in `scripts/` (not linted by CI): `uhid_shim.py` /
`uhid_upgrade_shim.py` (fake devices), `diff_app_capture.py` (vendor app vs builders),
`ble_scan.py` / `ble_enum.py` / `ble_probe.py` / `ble_snapshot.py` / `ble_mute_test.py`
(BLE discovery), `catalog_pcap_commands.py` / `pair_pcap_requests_responses.py` /
`build_replay_table.py` (pcap analysis), `mvo_0x4f_decrypt.py` (firmware cipher),
`gen_eq_golden.py` (writes `app/shared/golden/eq_curve.json` from `protocol/response.py`).

## Key Files

| File | Purpose |
|------|---------|
| `PROTOCOL.md` | Primary protocol reference — packet layout, checksum, commands, channel block format |
| `docs/context_user.md` | Device feature inventory and capture log (complete — all parameters reverse-engineered) |
| `docs/findings/*.md` | Analysis notes from Wireshark, EXE, DAT, BLE investigation |
| `docs/findings/FIRMWARE.md` | Firmware update protocol + custom-firmware feasibility (blocked until the SPI flash is read) |
| `docs/findings/FW0x4F_CIPHER.md` | MVsilicon chip-0x4F `.FW` cipher reverse-engineered (sibling DP-X10 image); reusable `scripts/mvo_0x4f_decrypt.py` |
| `usb1.pcapng` | 2736 packets — enumeration + full channel readback |
| `usb2.pcapng` | 566 packets — live EQ/filter parameter changes |
| `dsp_m2.dat` | Preset export (US002 format, 2387 bytes, 10×238-byte channel blocks) |

## Protocol Quick Reference

> `PROTOCOL.md` is the canonical protocol reference — this section is an agent
> cheat-sheet and may lag behind it on fine detail.

**Device:** VID=`0x8888`, PID=`0x1234`, USB Full Speed, HID CONTROL transfers (not Interrupt)

**Transport:** interface 4 (no interrupt endpoints → real hardware is not bound by OS HID
stacks; use pyusb/libusb, not hidapi). The **emulated** amp (uhid shim) *is* a HID device, so
`--transport hid` (`HidLayerTransport`, Linux hidraw) talks to it; Windows `hid.dll` is a
follow-up. OUT = SET_REPORT (0x21/0x09/wValue 0x0200), IN = GET_REPORT
(0xA1/0x01/wValue 0x0100). A **session-open packet** (CMD `0x05` addr=`0x00b7` sub=`0x1103`)
is mandatory after connect — otherwise READ_BLOCK returns a short `ee 55` refusal ACK.
`HidTransport.open()` sends it automatically. Live-verified 2026-07-04 (fw
`A239-A-DP603-U5.6-250110-DSP1452-BMP885`).

**OUT payload** (256 bytes): `[e0 a2] [CMD] [00] [ADDR uint16 LE] [SUB uint16 LE] [CSUM] [DATA...]`

**Checksum (universal):** `(sum(pkt[4:13]) - 0x20) & 0xFF`
- Exception: CMD `0x0a` places checksum at byte **[13]**, not [8]

**Channel address:** `ADDR = 0x00b7 + channel_number × 0x0100` (CH1=`0x01b7` … CH10=`0x0ab7`)

**Gain encoding:** `gain_byte = round(gain_dB × 10) + 0x78`; mute = `0x80`

**Known commands:**
- `0x04` WRITE_PARAM — write register (firmware string at `0x80f0`, keepalive at `0xa515`)
- `0x05` (addr=`0x00b7`, sub=`0x1103`) — session open, mandatory first packet
- `0x05` READ_BLOCK — read full channel state; wire bytes [6:8] are `04 CH`
  (LE u16 sub = `(CH << 8) | 0x04` — byte order matters, the checksum can't catch a swap)
- `0x05` **channel-flag family** (addr=`0xNNb7`, byte[6]=selector,
  byte[7]=`01`/`00`) — per-channel booleans, live-decoded 2026-07-06 via uhid
  shim. Selectors: `0x01`=mute, `0x02`=phase invert, `0x07`=EQ pass/bypass,
  `0x0d`=master mute (ch0). CLI: `write mute`, `write phase`, `write eq-pass`.
  Builder: `build_channel_flag(ch, sel, on)`. See PROTOCOL.md "CMD 0x05
  channel-flag family". EQ RST (reset) also uses selector `0x07` but at the
  fixed master addr with the channel in byte[7]: `write eq-reset`,
  `build_eq_reset(ch)` — byte[7]=`0xff` (`EQ_RESET_ALL`, `write eq-reset --all`)
  resets ALL channels. **Solo is NOT a device command** — the app (and
  `write solo`) mutes every other channel via this same mute selector
  (live-verified 2026-07-06); helper `commands.write.solo_packets(ch, on)`.
  **Speaker type** shares CMD 0x05 but with its own selector byte[6]=`0x30`
  and a 1..6 enum in byte[7] (HF..FF, menu order): `write speaker-type`,
  `build_speaker_type(ch, code)`, `constants.speaker_type_code`. See
  PROTOCOL.md "Speaker type". **Input source select** is CMD 0x05 at the
  global addr `0x00b7` with two registers: `write source --tier low`
  (selector `0x26`, byte[7]=keepalive source ID 0..3) and `write source
  --tier high` (selector `0x0e`, byte[7]=0 BT / 1 USB-disk). Builders
  `build_source_low/high`. See PROTOCOL.md "Input source select".
- `0x0a` WRITE_DSP — real-time DSP write; sub `0x05`=HPF freq; **EQ band
  = sub `0x08 + (band-1)`** (band 1..31 → sub `0x08`..`0x26`), one atomic
  packet carries freq[7:11]+gain[11]+Q[12] (Q byte = round(Q×10)), no trailer,
  no commit. All three live-verified. `write eq`, builder `build_eq_band`,
  `constants.eq_band_sub`, `eq.q_to_byte`. (The old `sub 0x26 GAIN` from pcaps
  was actually EQ band 31, not a channel gain.)
  **DANGER: never send `0x0a` to CH0 (addr `0x00b7`)** — it force-switches the
  input source to high level (payload ignored), not a volume write.
- `0x08` **float-write family** — float32 at `[7:11]`, checksum `[11]`, applies
  immediately. Sub-byte `[6]` selects the parameter: master volume = `0x0c`
  addr `0x00b7`; channel N fader = `0x03` (dB); channel N delay = `0x04` (ms);
  all channel subs at addr `0xNNb7`. Live-captured via the uhid shim. CLI:
  `write master`, `write gain`, `write delay`. Builders:
  `build_write_master_volume`, `build_channel_gain`, `build_channel_delay`
  (shared `_build_volume_write`). See PROTOCOL.md "CMD 0x08 float-write family".
  **Preset save/recall** also rides CMD 0x08 but sub-byte `0x06` (addr
  `0x00b7`): byte[7]=`0x80|slot` saves, `slot` recalls (M1..M6); checksum
  `(sum(pkt[4:11])-0x20)` at [11]. CLI `preset save`/`preset recall`;
  builders `build_preset_save/recall`. See PROTOCOL.md "Preset save / recall".
- `0x1c` CHANNEL-GROUP TABLE (addr `0x00b7`): 12 u16 LE bitmasks at
  `[7:31]`, checksum `[31]` over `sum(pkt[4:31])`. sub `0x28` = BRIDGE
  (CH7+CH8 = group {7,8}; `write bridge`, `build_bridge(on)`); sub `0x21` =
  channel LINK (`write link`, `build_link(groups)`/`build_link_reset()`). The
  app sends a link reset before every bridge change — so does `write bridge`.
- `0x20` ROUTING — one packet per output (addr `0x0Nb7`); row `pkt[6:35]` ==
  channel READ_BLOCK `[0:29]`. Crosspoint = `0x80 + percent`: HL-1..6
  (high-level inputs) `[7:13]`, LL-1..6 (low-level/RCA) `[15:21]`, BT/UDISK/OPT
  L,R `[23:29]`, USB L,R `[31:33]`; `[29:31]`/`[33:35]` unknown (copied
  through). Checksum `[35]`. **Read-modify-write** like the app:
  `build_routing_row(ch, routing_row_from_block(block), {"LL-3": 40})`; CLI
  `write routing -o N --set LL-3=40` (or `IN-3=40 --bank low|high`). The
  2026-07-06 "structural template" decode was wrong (re-decoded 2026-12-09).
- `0x05` @ `0x00b7` more selectors (2026-12-09, from the app): `0x70`
  input sensitivity 0/1/2 = 6/20/36 V (`write sensitivity`); `0x0b` delay
  display unit ms/cm/inch (`build_delay_unit`); **`0x01` byte[7]=`0xcc` =
  FACTORY RESET** — never send a channel flag to ch 0 (`build_channel_flag`
  refuses; master mute is `0x0d`). There is no "DSP commit" packet.
- `0x2c` ALL-GAIN VECTOR (addr `0x00b7`, byte[6]=`0xc0`, 2026-12-14): ten
  float32 dB at `[7:47]`, checksum `[47]`; the vendor app sends it after a
  linked gain change. `build_gain_vector`, engine `channel.set_gains`. Link
  tables put the mask in the **leader** (selected-at-edit) entry:
  `build_link(groups, leaders)`. See PROTOCOL.md "All-channel gain vector".
- **CMD 0x04 has no checksum**: the app reuses its send buffer, so bytes past
  a command's checksum (and keepalive byte[8]) are stale leftovers.
- Builders enforce the app's value ranges (`constants.*_RANGE_*`): channel
  gain −60..0 dB, master −60..+6, EQ ±12, delay 0..20.01 ms, crossover freq 19.6..20600 Hz (HPF OFF = 19.6, LPF OFF = 20600), EQ freq 19.7..20600, Q 0.4..15.

**Master volume = one value per source, two controls** (resolved 2026-07-05,
re-verified bidirectionally over BLE 2026-07-12): the software "Main" fader and
the remote knob (0–35 steps) both show the CH0 block float [9:13] (= keepalive
echo float); each input source stores its own level. Live BLE test watched the
physical knob move the CH0 float in real time, and a BLE write to the float
updated the RC panel's displayed step too — see PROTOCOL.md "Volume
terminology" point 5 and docs/findings/BLE.md "Master volume verification".
CLI: `read master` (CH0 block), `read knob-vol` (keepalive; also shows the input
source — keepalive byte [11]: 0=high level, 1=low level, 2=opt, 3=USB AUDIO).
CH0 block [27:31] float = factory noise gate (−88.0). **Noise gate write**
(factory-locked): `get`=CMD 0x04 reg `0xa212` @ 0x00b0, `set`=CMD 0x08 sub
`0x12` (float dB @ 0x00b7), `on/off`=CMD 0x05 sel `0x29`. CLI `write
noise-gate get|set --db X|on|off`; builders `build_noise_gate_get/set/onoff`.
See PROTOCOL.md "Noise gate".

**Slope codes** (live-verified 2026-07-06): `dB/oct = (code+1)*6`, so `0x00`=6
… `0x05`=36 … `0x07`=48. (Corrects the old guess — `0x03` is 24 dB not 12;
dsp_m2.dat's "unknown `0x01`" is 12 dB.) **Filter type** byte: `0x00`=Linkwitz-
Riley, `0x01`=Bessel, `0x02`=Butterworth. HPF=CMD 0x0a sub `0x05`, LPF=sub
`0x06`; both freq[7:11]+slope[11]+type[12]. `write hpf`/`write lpf`.

## Adding New Write Commands

Pattern for adding a new `write <param>` subcommand (e.g. LPF, EQ band gain):

1. Add the sub-address constant to `protocol/constants.py`
2. Add `run_write_<param>` to `commands/write.py` following the `run_write_hpf` pattern:
   - build packet with the matching `build_*` (wrap it: builders raise ValueError)
   - dry-run path: `_dry_run_print(intent, bytes(pkt))`
   - commit path: one `transact(pkt)` — there is NO commit packet
   - verify against the vendor app: capture it via the uhid shim and run
     `scripts/diff_app_capture.py` (see PROTOCOL.md "Differential check")
3. Wire the CLI command in `cli.py` under `write_app`
4. Add a test in `tests/test_packet.py` or a new file

## Research Logging

`warn_unknown(kind, observed, context)` in `logging.py` fires on any unexpected byte — slope codes, Q values, unknown commands, unexpected trailers. Every call:
- Prints a WARN line to the console pointing at the log file
- Appends a `decode_note` JSON record to the research log

**Log locations:**
- macOS: `~/Library/Logs/octapro/research.jsonl`
- Linux: `~/.local/state/octapro/research.jsonl`

Query: `jq 'select(.kind=="decode_note")' research.jsonl`

## What Is Still Unknown

**Nothing major remains** — every device control is now reverse-engineered and
exposed via the CLI (2026-07-06, via the uhid shim): master vol, faders, delay,
mute, phase, solo (macro), bridge, speaker type, 31-band EQ (gain/freq/Q), EQ
pass, EQ reset (per-channel + all), HPF+LPF (freq/slope/type), input source
(high+low), routing matrix (all 10 outputs, both input banks), channel link,
input sensitivity, preset
save/recall (M1-M6), the factory-locked noise gate (get/set/on-off), and full
`.dat` preset file round-trip (`preset show/import/export`; routing excluded
from import, see PROTOCOL.md ".dat / import-export").

**Transports:** every command above also runs over Bluetooth LE, not just USB
(2026-07-12) — `BleTransport` (`transport/ble.py`) carries the identical
protocol over the `0xAE00` GATT bridge (see PROTOCOL.md / `docs/findings/BLE.md`
"CMD over BLE"). Selected via `octaproctl ble connect` / `--transport ble`,
persisted in a per-user JSON config (`octapro.config`) — see README.md
"Transports". BLE is ~50× slower per transaction than USB (READ_BLOCK ≈
0.3–0.55 s vs ≈ 7 ms; see docs/findings/BLE.md "Timing"), so the keepalive
interval is per-transport (`KeepaliveMixin.keepalive_interval_s`: USB 0.45 s,
BLE 1.0 s) for the CLI, and the CLI BLE response timeout is 5 s. The engine (api 2) instead uses
a master-read heartbeat, 80 ms GATT pacing, adaptive 8..20 s timeouts, and completes BLE writes on
the GATT acknowledgement (docs/findings/BLE.md "Desktop app"; unverified on hardware). Optionally still open: CMD
`0x90` car-preset table, `01 fe` media/U-disk namespace, BLE MTU negotiation.

## Analysis Tools (installed on this machine)

### System tools
| Tool | Location | Use |
|------|----------|-----|
| `tshark` | `/usr/bin/tshark` | CLI PCAP dissection — primary PCAP tool |
| `radare2` / `r2` | `/usr/bin/radare2` | Disassembly, binary patching, scripting |
| `ghidra` | `/snap/bin/ghidra` | Decompiler — best for finding undiscovered HID commands in the EXE |
| `binwalk` | `/usr/bin/binwalk` | Entropy map, detect compressed/embedded sections in the EXE |
| `7z` | `/usr/bin/7z` | Unpack NSIS/Inno Setup installers to extract embedded DAT/config files |
| `wine` | `/usr/bin/wine` | Run the Windows config EXE to generate live USB traffic for capture |
| `strings` | `/usr/bin/strings` | Quick string scan of the binary |
| `xxd` / `hexdump` | `/usr/bin/` | Raw hex inspection |
| `foremost` | `/usr/bin/foremost` | File carving from raw binary dumps |
| `yara` | `/usr/bin/yara` | Pattern rules — scan for HID magic bytes (`e0 a2`) across the binary |
| `jq` | `/usr/bin/jq` | Query `research.jsonl` |

### Python libraries (in project venv)
| Library | Use |
|---------|-----|
| `pefile` | Parse PE headers, import table, resources from the Windows EXE |
| `scapy` | Scriptable PCAP parsing as an alternative to tshark |
| `capstone` | Disassembly engine callable from Python scripts |

### Recommended workflow for EXE analysis
1. `7z l <setup.exe>` — check if it's a self-extracting installer; unpack with `7z x`
2. `binwalk <app.exe>` — entropy map to find compressed/encrypted sections
3. `strings <app.exe> | grep -iE "hid|usb|0x|e0a2"` — quick string pass
4. `pefile` (Python) — dump imports, section names, embedded resources
5. `ghidra` — decompile to C pseudocode; search for HID `WriteFile`/`HidD_SetOutputReport` calls to find command-building functions
6. `yara` — write a rule for the `e0 a2` HID magic and scan the binary + memory dumps

## Useful tshark One-Liners

```bash
# Dump all URB OUT payloads (host→device)
tshark -r usb1.pcapng -Y "usb.transfer_type == 2 && usb.endpoint_address.direction == 0" -T fields -e usb.capdata

# Follow a single parameter change
tshark -r usb2.pcapng -Y "usb.capdata" -T fields -e frame.number -e usb.capdata | head -40
```

## Autoflow

Configured with /autoflow-init on 2026-12-10. Used by /autoflow-discovery and /autoflow-delivery.

### Public repository (mandatory before every push)

This repo is **public**. Before every push (and before opening or updating a PR) the root agent
reviews the full outgoing diff (`git diff origin/master...HEAD`, plus new untracked files) and
removes or leaves out anything that should not be public. Model-based review is enough; ask the
user only when unsure.

- Never publish: secrets/tokens/keys/passwords; personal data (real name, personal email, home
  paths, hostnames, LAN IPs, MAC/BLE addresses and serial numbers of the owner's devices, photos);
  proprietary vendor material (vendor EXEs, `.FW` images, decrypted firmware, vendor archives such
  as `TUNING.rar`, vendor docs); session transcripts, local tool config, scratch output.
- `vendor/` is local-only (excluded via `.git/info/exclude`); never `git add -f` it.
- Commit identity: `nikakoy <nikakoy131@users.noreply.github.com>` (never a personal email).
- Prefer pointing to how to reproduce (scripts, hashes) over committing third-party binaries.
- Wording: do not use the word "crack" in names, docs, branches, commits or PRs; use reverse
  engineering / discovery / analysis.
- Record in the PR description what was checked and what was deliberately left out.

### Repos

| Folder | Role | Check before push | Slow suites (where they run) | CI | Deploys from main |
|---|---|---|---|---|---|
| `.` (single repo) | Reverse-engineering research + `octaproctl` Python CLI | `uv run ruff check src tests && uv run mypy src && uv run pytest`; for `app/` changes also `app/vm/check.sh` | VM end-to-end scenarios (`app/vm/run-all.sh`, Linux VM, screenshots) | yes (tests: ubuntu-26.04 + macOS, Python 3.15; app build + self-test: ubuntu-26.04, macOS, Windows) | no; a pushed `v*` tag triggers release.yml (wheel), an `app-v*` tag app-release.yml (installers) |

- Default branch: `master`. Feature branch name = spec folder name (`NNN-short-name`).
- Deploy order: n/a (single repo). Exceptions: none.
- Health checks after deploy: none (no running service).

### Delivery tooling

- Only `gh api` REST works (no `gh pr`, no GraphQL). Open request: `gh api -X POST
  repos/nikakoy131/audiobeat-octapro-8-2-reverse/pulls -f title=... -f head=... -f base=master -f body=...`;
  pipeline status: `gh api repos/nikakoy131/audiobeat-octapro-8-2-reverse/commits/<sha>/check-runs`;
  retry a job: `gh api -X POST repos/nikakoy131/audiobeat-octapro-8-2-reverse/actions/runs/<run_id>/rerun-failed-jobs`
  (the macOS job is a known flake); merge: `gh api -X PUT
  repos/nikakoy131/audiobeat-octapro-8-2-reverse/pulls/<n>/merge -f merge_method=squash -f sha=<head>`.
- Release/versioning: version comes from git tags (hatch-vcs). Tag only for a release task: `vX.Y.Z` = CLI wheel (release.yml), `app-vX.Y.Z[-alpha.N]` = desktop installers (app-release.yml; `-` suffix = pre-release).

### Limits

- Never touch: nothing beyond the "Public repository" rules above.
- Read-only access allowed: not applicable.
- Real amp hardware is not connected to the agent. Run any `octaproctl` command (including
  `--commit` writes and `probe`) freely against the **emulated** setup: `scripts/uhid_shim.py`
  (fake device) in the local QEMU VM, with the vendor app under wine for differential checks
  (`scripts/diff_app_capture.py`, see PROTOCOL.md "Differential check"). Do not run the shim as
  root on the host's `/dev/uhid`; use the VM.
- Machine: 4 cores; heavy jobs one at a time.

### Approval

- Default mode: full-auto.
- Owner decision (2026-12-14): full-auto, no manual approvals for push, PR, merge and tag (this
  replaces the 2026-12-11 rule). For the desktop app a VM end-to-end run on the emulator with
  screenshots still comes before merge (constitution), recorded in the PR; the owner is told, not
  asked. Tags are pushed only when the task is a release.
- Always stop and ask: cannot be implemented as specified; repeated real failures; data loss or
  security risk; anything the public-repo review is unsure about.

### Agents

| Step | Model |
|---|---|
| discovery, specify, clarify, plan, tasks, analyze | opus |
| implement (fresh context, starts from the spec folder) | sonnet |
| orchestration, requests, pipelines, merge, deploy checks, records | root (session model) |

Progress: `.specify/scripts/bash/progress.sh <feature> <state> "<ref>: <plain sentence>"` from
the main checkout; states `started task-done blocked needs-owner done failed`.
