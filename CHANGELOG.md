# Changelog

All notable changes to `octaproctl` and the reverse-engineering research for the Audiobeat OctaPro 8.2 / SP601 are documented here.

## [Unreleased]

### Fixed - desktop app 0.2.1 (spec 008)
- macOS: the bundle is ad-hoc signed inside out (nested engine Mach-O first, then the app) before
  the dmg is built, and CI verifies the mounted dmg like a download; the first-run steps are
  documented ("Open Anyway" / `xattr -dr com.apple.quarantine`).
- The engine loads libusb from the `libusb-package` wheel (bundled on macOS and Windows); a missing
  libusb is the new engine error `USB_LIBRARY_MISSING` (-32014) and `engine.hello.usb`.
- The status box shows `No amp found` / `No USB library` instead of the raw error code; the full
  detail is in the link log.

### Added - desktop app (`app/`, specs 001-003)
- Tauri + web desktop app over a packaged Python sidecar engine (`octapro-engine`, JSON-RPC 2.0
  over stdio, `api_version` 1) with a stateful emulator and a QEMU VM test harness (001, #11).
  Built for Linux, macOS and Windows, tested on Linux only, unsigned, USB only.
- Main mixer window: faders, EQ graph and table, crossover, mute/solo/phase, delay, link,
  master (002, #12).
- Dialogs and new engine methods: `events.subscribe`, route matrix (`routing.set`), bridge (`bridge.set`), preset
  save/recall (`preset.save`, `preset.recall`), `.dat` `preset.import`/`preset.export`,
  `sensitivity.set`, `noise_gate.measure`/`set_threshold`/`set_enabled`, and `eq.reset {all: true}`
  (003, #15).

### Fixed (differential check against the vendor app, 2026-12-09)
Ran the vendor app under wine in an isolated VM against the uhid shim, drove
every control, and diffed each packet with our builders
(`scripts/diff_app_capture.py`, new).
- **Routing (`write routing`) was wrong**: the row holds two IN-1..6 banks
  (high-level `[7:13]`, low-level/RCA `[15:21]`); the builder wrote only the
  high-level bank and overwrote the low-level bank with a "structural" template.
  Now read-modify-write from the channel block, like the app. **Breaking CLI**:
  `--levels "p1,…,p14"` → `--set LL-3=40` (repeatable; `IN-n` + `--bank`).
- **No range checks**: `write gain --db 20` etc. were silently clamped/wrapped by
  the byte encoders. Builders now enforce the app's ranges (gain −60..0, master
  −60..+6, EQ ±12 dB, delay 0..20.01 ms, freq 20..20600 Hz, Q 0.4..20 per the manual).
- `write bridge` now sends the link-table reset first, as the app does.
- Preset save no longer sends a fake `0x80` byte[12] "trailer" (stale app data).
- Removed `build_dsp_commit` (it was a mute packet; at ch 0 it sat one byte
  from **factory reset**), and `build_channel_flag` now refuses ch 0.

### Added
- `write link` (CMD 0x1c sub 0x21 channel link table), `write sensitivity`
  (6/20/36 V, selector 0x70), `build_delay_unit` (selector 0x0b). Factory
  reset (selector 0x01 / 0xcc @ master) documented — deliberately no builder.

### Added — firmware research (2026-12-09)
- `docs/findings/FIRMWARE.md`: vendor `.FW` container format, the USB firmware
  update protocol (mode entry via HID Feature `00 55`, transfer at usage
  `0xAA55`, `cxxx`/`codedata`/`constdat`/`upinfo`, 4 KB chunks acked with
  `0x55`) confirmed end-to-end in an emulator, board IDs (ADAU1462, sanded
  MCU, SPI flash), and why custom firmware is blocked without opening the amp.
- `scripts/uhid_upgrade_shim.py`: fake update-mode HID device for running a
  vendor flasher in a VM.

### Added — firmware cipher reverse engineering (2026-12-10)
- `docs/findings/FW0x4F_CIPHER.md`: reverse-engineered the address-keyed XOR cipher for
  MVsilicon chip family `0x4F`, using only a public sibling-device `.FW` file
  (no donor corpus or device dump) — known-plaintext anchors from zero padding,
  then an NDS32 opcode-model bootstrap, reaching 94.4% real-instruction
  disassembly. Verified via a recovered jump table and readable debug strings.
  Cross-checked the decrypted code against `PROTOCOL.md`'s command magics
  (`e0a2`/`a515`/`9909`/`80f0`): none found, confirming this chip handles the
  container/USB/SPI transport layer, not our device's HID command protocol.
- `scripts/mvo_0x4f_decrypt.py`: packages the whole pipeline (container parse,
  chip-ID check, key derivation, anchor solve, opcode-model bootstrap) as one
  reusable command, for use the moment a real SPI flash dump exists — only
  applies if our amp's sanded MCU is the same `0x4F` chip family, unconfirmed.

### Changed
- **Breaking CLI restructure**: unified file (`parse-dat`/`import-dat`/`export-dat`) and
  device-slot (`write preset-save`/`write preset-recall`) presets into one `preset` group
  (`preset show/import/export/save/recall`); flattened `dump channel N` → `dump N`; merged
  `write source-high`/`write source-low` into `write source --tier high|low --to <name>`.
- Root `--help` no longer calls the tool "Read-only" — it has 19+ write commands.
- Deduplicated the 21 repeated inline `--commit` option definitions into a shared CLI type.
- Moved research journals (`FINDINGS_*.md` → `docs/findings/*.md`) and `CONTEXT_USER.md`
  (→ `docs/context_user.md`) out of the repo root; relabeled the latter's fully-completed
  "Still to Capture" list as a capture log.

### Fixed
- `parse_routing` read 32 bytes instead of 30, misreading the first 2 bytes of the
  per-channel gain float32 as bogus routing levels — affected `read channel`, `parse-dat`,
  and `monitor`.
- `read channel` now surfaces the previously-decoded-but-hidden gain, delay, speaker type,
  and HPF/LPF filter type; `dump --annotate` and `monitor`'s live diff updated to match.

## [0.2.0] — 2026-04-24

### Added

#### Analysis Scripts (`scripts/`)
- **`catalog_pcap_commands.py`** — Scapy-based tool that extracts all unique `(CMD, ADDR, SUB)` signatures from `.pcapng` files without requiring `tshark`. Handles USBPcap CONTROL-transfer offsets (OUT magic at raw byte 36, IN magic at byte 30). Produces a sorted table of every distinct command seen across captures.
- **`pair_pcap_requests_responses.py`** — Pairs each OUT request packet with its next IN response (within a 5-packet lookahead window) and prints per-signature status code, data length, address, and the first 48 bytes of response payload. Used to discover the keepalive-response float32 main-volume field and the two commit-trigger variants.

#### Research Findings (`FINDINGS_MANUAL_GAP.md`)
- Full inventory of all ~25 features listed in the HIFI-X12 EN V201120 manual cross-referenced against reverse-engineered protocol status (✅ confirmed / ⚠ partial / ❌ unknown / 🔶 candidate).
- Complete 55-signature command catalog derived from `usb1.pcapng` + `usb2.pcapng`.
- EXE static-analysis findings: allocator address (`0x117e850`), 1044-byte packet-builder struct layout, `[eax+8]=0xb7` as ADDR_LO, `[eax+0xf]` as PARAM_BYTE, and the three message-type families (0x02 single writes, 0x03 indexed/EQ-band writes at stride 0x28, 0x1a speaker-type writes with count=6).
- Speaker-type write hypothesis: 6 speaker types (HF/MF/LF/MHF/MLF/FF) mapped to EXE handler PARAM values 0x01–0x06 / 0x81–0x86.
- Keepalive response discovery: CMD 0x04 SUB `0xa515` IN response carries a little-endian `float32` main-volume value at payload bytes [4:8] (6.0 dB in `usb1`, 0.0 dB in `usb2`).
- Two commit-trigger variants identified: CMD 0x05 addr=`0xNNb7` with SUB `0x0001` (REG_HI=0x00) vs `0x0101` (REG_HI=0x01) — significance still under investigation.
- CMD `0x08` / `0x1c` carry a bit-doubling capability bitmap payload; not yet reverse-engineered.
- 14-item priority capture plan ranked by unlock value (LPF write, EQ band gain/Q, routing write, mute, phase, delay, preset save/load, speaker type, main volume, crossover type).

#### Protocol Documentation (`PROTOCOL.md`)
- Added confirmed IN-response status code table (`0x000f` keepalive, `0x002f` short info, `0x006a` firmware banner, `0x008d` master-channel block, `0x00f6` full channel-state block).
- Added CMD 0x05 commit-trigger section documenting the two SUB variants and commit-sequence timing.
- Added speaker-type write candidate section with PARAM encoding table.
- Added main-volume write hypothesis (WRITE_DSP sub-address not yet confirmed on wire).
- Added full 55-signature command catalog reference pointing to `FINDINGS_MANUAL_GAP.md`.

#### Project Dependencies (`pyproject.toml`)
- Added `pefile>=2024.8.26` — PE header / import-table / resource parsing for the Windows config EXE.
- Added `scapy>=2.7.0` — scriptable PCAP parsing (workaround for AppArmor-restricted `tshark` on Ubuntu).
- Added `capstone>=5.0.7` — Python-callable disassembly engine for EXE binary analysis.

#### Developer Tooling
- **`CLAUDE.md`** — Added comprehensive analysis toolchain section documenting every installed tool (`tshark`, `radare2`, `ghidra`, `binwalk`, `7z`, `wine`, `yara`, `foremost`, `xxd`) with recommended EXE analysis workflow and useful tshark one-liners.
- **`.gitignore`** — Added `.analysis/` scratch directory (holds pcap copies, disassembly dumps, and temporary analysis artifacts that should not be committed).

### Changed
- `PROTOCOL.md` "Still Unknown" section restructured and expanded with richer context from manual-gap analysis.

---

## [0.1.0] — 2026-04-23

Initial alpha release of the `octaproctl` CLI.

### Added
- `octaproctl info` — handshake + firmware banner
- `octaproctl read [CH]` — decode full channel state (HPF freq/slope, LPF freq/slope, EQ 31-band, gain/mute, routing)
- `octaproctl dump [CH]` — raw hex + annotated hex of a 242-byte READ_BLOCK response
- `octaproctl parse-dat <file>` — parse US002 `.dat` preset exports (10 × 238-byte channel blocks)
- `octaproctl monitor [CH]` — live poll loop with diff highlighting
- `octaproctl probe` — raw packet sender with `--commit` safety gate
- `octaproctl write hpf` / `write gain` — real-time DSP writes with dry-run default
- `octaproctl decode-pcap` — offline `.pcapng` decode (requires `tshark`)
- Full offline test suite: 57 tests covering checksum, packet builders, channel decoder, DAT parser, EQ parser, gain codec
- `PROTOCOL.md` — primary protocol reference (packet layout, checksum, channel block format, known commands)
- `CONTEXT_USER.md` — device feature inventory and "Still to Capture" priority list
