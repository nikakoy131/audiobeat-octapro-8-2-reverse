# Research: Cross-platform desktop app foundation + EQ-graph prototype

**Feature**: 001-desktop-app-foundation | **Date**: 2026-12-10

This file is self-contained: the implement agent reads only this folder. Part A copies the key
facts of the discovery study (2026-12-10). Part B records the owner's final decisions. Part C
records the planning decisions made for this feature (Decision / Rationale / Alternatives).
Nothing here is copied from vendor files; the original UI is described in words only.

---

## Part A — Discovery facts (2026-12-10)

### A1. What the repo already provides (reused unchanged)

| Area | Status | Use in this feature |
|---|---|---|
| Packet builders `src/octapro/protocol/packet.py` | Every write the vendor app sends (master, gain, delay, mute, phase, bridge, link, speaker type, 31-band EQ, EQ pass/reset, HPF/LPF, source, routing, sensitivity, presets, noise gate), with the vendor app's value ranges (`constants.*_RANGE_*`) and channel-0 safety guards | The engine calls these builders; it never re-encodes packets |
| Parsers `channel.py` (242-byte block → `ChannelBlock`, `MasterBlock`), `eq.py` (31 × 6-byte bands), `packet.parse_keepalive_knob_vol` / `parse_keepalive_source`, `gain.py`, `knob_vol.db_to_knob`, `dat.py` | Complete | Engine replies and events are built from these |
| Transports `transport/hid.py` (pyusb, interface 4), `ble.py` (bleak), `base.py` (`Transport` protocol + `KeepaliveMixin` lock/keepalive thread) | USB on Linux/macOS, BLE everywhere | New HID-layer transport plugs into the same factory |
| Config `config.py` | JSON per user; Linux and macOS paths only; kinds `usb`/`ble` | Add kind `hid` and a Windows path |
| Tests | 227 offline tests (0.33 s); golden packet bytes in `tests/test_packet.py` | Conformance suite; engine golden tests extend it |
| Emulator `scripts/uhid_shim.py` + `docs/iface4_report_descriptor.bin` + `docs/replay_table.json` | Fake amp on `/dev/uhid` inside the local QEMU VM | End-to-end target for every scenario |
| Differential check `scripts/diff_app_capture.py <shim.log> [-v]` | Classifies every logged OUT packet as MATCH / MATCH* / MISMATCH / NO-BUILDER against the builders | Packet comparison step of the VM harness |

Value ranges enforced by builders: channel gain −60..0 dB, master −60..+6 dB, EQ gain ±12 dB
(0.1 dB steps, `gain_byte = round(dB×10)+0x78`), EQ/crossover frequency 20..20600 Hz, Q 0.4..20
(`q_byte = round(Q×10)`), delay 0..20.01 ms. EQ band write = CMD `0x0a`, sub `0x08+(band−1)`,
one packet carries freq + gain + Q. HPF/LPF = CMD `0x0a` sub `0x05`/`0x06` with slope code
(`dB/oct = (code+1)×6`, 6..48) and filter type (0 = Linkwitz-Riley, 1 = Bessel, 2 = Butterworth).
CMD `0x0a` to channel 0 and any channel flag to channel 0 are forbidden (input-source switch /
factory reset). A session-open packet (CMD `0x05`, addr `0x00b7`, sub `0x1103`) is mandatory after
connect. Keepalive every 0.45 s on USB; its response carries master volume float [12:16] and input
source byte [11].

### A2. The original vendor app's UI (described in words, for the clone)

- A Qt Widgets app with a custom **dark charcoal skin and green highlights** (style-sheet based);
  it does not look like a stock Windows app. All artwork must be redrawn by us.
- **Top bar**: connection badge (`Disconnect` red / `Connected` green), an options menu (language,
  factory reset, noise-gate threshold, version info, firmware upgrade), Bridge, Save, Load buttons.
- **Source panels**: "High source" (BT / USB disk) and "Low source" (high level / low level /
  optical / USB) drop-downs.
- **EQ graph**: response curve on a logarithmic frequency axis 20 Hz–20 kHz with a ±dB grid. Each
  of the 31 band points is draggable: up/down = gain, left/right = frequency; small green arrow
  handles next to the selected point change Q. Values update live. An "EQ PASS" overlay appears
  on the graph when the EQ is bypassed.
- **EQ parameter grid** under the graph: 31 columns × Freq / Q / Gain rows; values typed, changed
  with the mouse wheel or arrow keys; Pass and RST buttons.
- **Crossover panel**: HPF and LPF, each with type (LR / Bessel / Butterworth), a frequency slider
  plus text field and a slope drop-down (6–48 dB/oct); HPF/LPF can also be dragged on the curve.
- **Channel strips** CH1–CH10: speaker-type drop-down (HF/MF/LF/MHF/MLF/FF), vertical fader
  (0…−60 dB, OFF), mute icon, dB field, 0°/180° toggle, link checkbox.
- **Main volume**: vertical fader (+6…−60 dB, OFF), mute, dB readout.
- **Delay panel**: top view of a car with 10 value fields and a seat-selection dot; unit ms/cm/inch.
- **Routing**: 10 outputs × (HL1-6, LL1-6, BT/UDISK/OPT L/R, USB L/R) grid of 0–100 %.
- **Modal dialogs**: preset save/load (round M1–M6 buttons, export/import), bridge confirmation,
  factory-reset warning, noise gate get/set.

Only the connection badge, the channel selector and the EQ graph (with a numeric readout of the
selected band) are built in this feature.

### A3. Device access per operating system (deciding constraint)

| OS | How the amp's control interface (USB interface 4) is reached | Notes |
|---|---|---|
| **Windows** | The **in-box HID class driver** binds interface 4. The vendor app uses `hid.dll` (`HidD_SetOutputReport` / `HidD_GetInputReport`, 257-byte buffers = report ID 0 + 256 bytes) and SetupAPI enumeration. **No WinUSB, no Zadig, no driver install** — replacing the driver would break the vendor app. | Interface 3 (media keys) is also HID with the same VID/PID; pick the vendor usage page `0xFF00` (or `MI_04` in the path). The Python `hidapi` 0.16 wheel has `get_input_report` but **no `send_output_report`**, so use ctypes on `hid.dll` + `setupapi.dll`. Not hardware-verified; pre-test under wine with the emulator. |
| **Linux** | usbhid does not bind (no interrupt-IN endpoint), so libusb/pyusb as today. | Needs a udev rule (`ATTRS{idVendor}=="8888", ATTRS{idProduct}=="1234", TAG+="uaccess"`) — later installer feature. |
| **macOS** | Not claimed by IOKit HID → libusb/pyusb works without a kext (verified live 2026-07-04). | Bluetooth (v2) would need `NSBluetoothAlwaysUsageDescription`. |
| **Browser (WebHID/WebUSB)** | Not viable (WebHID only sees OS-bound interfaces; WebUSB blocks HID class). | |

**Emulator**: the shim creates a **hidraw** node, not a USB device, so libusb cannot see it. Two
clean test paths, both used here: (1) a Linux hidraw backend (same shape as the Windows backend),
(2) the Windows build under **wine**, whose `hid.dll` maps to hidraw (this is how the vendor app
was captured against the shim).

Interface-4 HID report descriptor (from `docs/iface4_report_descriptor.bin`): usage page `0xFF00`,
usage 1, one 256-byte input report, one 256-byte output report, one 1-byte feature report, **no
report IDs**. On hidraw: `write()` of `00` + 256 bytes → the shim sees `UHID_OUTPUT` (size 257);
`ioctl(HIDIOCGINPUT(257))` with buffer[0]=0 → the shim sees `UHID_GET_REPORT` and replies
(Linux ≥ 5.11).

### A4. Measured and sourced numbers

- PyInstaller 6.22.3 **one-dir** build of pyusb + libusb-package + bleak (scratch test, removed):
  **30 MB on disk / 14 MB tgz, ~0.2 s wall start, ~33 MB RSS**. Excluding bleak should shrink it.
- Same + PySide6 6.12.1: 156 MB on disk / 64 MB tgz untrimmed (rejected, too big).
- Third-party figures (orders of magnitude only): Tauri 2 app ~3–10 MB, ~0.4 s start, 40–170 MB RSS
  (system webview); Slint ~5–15 MB, ~30–45 MB RSS with the software renderer; Electron 85–250 MB.
- Versions checked 2026-12-10: tauri 2.13.0, Slint 1.19.1, PyInstaller 6.22.3, nusb 0.2.9,
  hidapi crate 2.6.x, btleplug 0.13.5.

### A5. Stack comparison summary (discovery)

Tauri 2 (web UI) ★★★★★; Slint ★★★★ (native, lowest RAM, GPLv3 / royalty-free / commercial licence —
royalty-free licence allows desktop apps with an attribution requirement); Qt C++ ★★★; PySide6 ★★★
(too big); Wails, Flutter, Avalonia, Electron ★★; Compose, GPUI, Python GUIs ★. Architecture
options: (a) Rust port of the protocol, (b) Python core as a sidecar, (c) PySide6 only.

### A6. Reference projects (read only, never copy code)

openDSP-4x4 (AGPL-3.0, WebHID DSP controller — closest analogue), minidsp-rs (Apache-2.0, Rust
daemon + web UI split), SotF (GPL-3.0, EQ widgets). Biquad maths: RBJ Audio-EQ-Cookbook
(public domain).

---

## Part B — Owner decisions (final, 2026-12-10)

1. **Goal**: a multiplatform desktop app (macOS, Linux, Windows) that copies the original app's
   UI (same layout, dark/green skin and workflow; assets redrawn by us), built on this CLI's
   protocol knowledge. Must be **fast** (quick start, responsive live EQ/faders, low CPU/RAM),
   **small** (small bundle), and easy to build and install on all three OSes.
2. **Architecture**: Tauri 2 shell + the existing Python core (`octapro` package) as a **sidecar**
   process. A Rust port of the protocol is deferred (not in this feature).
3. **UI technology**: undecided between (a) web UI in Tauri (TypeScript + canvas/SVG) and
   (b) Slint native. This feature builds the interactive EQ graph in **both**, measures size /
   start time / RAM, takes screenshots, and ends in a decision report.
4. **v1 product scope** (later features): USB only on all three OSes; BLE is v2; no
   firmware-update screen.
5. **Signing**: everything unsigned at first (Gatekeeper/SmartScreen workarounds documented in the
   README later).
6. **Repo layout**: same repo, app code under `app/`. The constitution needs an amendment for app
   checks and a Windows CI runner: **not edited here**; the proposed text is in plan.md
   ("Waits for the owner").
7. **Approval**: nothing is pushed or merged without the owner's approval, and only after full
   testing in the VM on the USB emulator with screenshots shown to the owner.

---

## Part C — Planning decisions

### C1. Sidecar message protocol
- **Decision**: JSON-RPC 2.0, one compact JSON object per line (UTF-8, `\n`) on the engine's
  stdin/stdout; diagnostics only on stderr. Integer `api_version` (starts at 1) returned by
  `engine.hello`; the client refuses a different major. Spelled out in
  [contracts/engine-api.md](./contracts/engine-api.md).
- **Rationale**: trivial to implement in Python (stdlib `json`), Rust (`serde_json`) and to
  golden-test as `.jsonl` transcripts; request IDs give request/reply pairing; notifications
  (no `id`) are a natural fit for events.
- **Alternatives**: gRPC/protobuf (heavy for a sidecar), HTTP on localhost (ports, firewall
  prompts on Windows), msgpack (not human-readable in logs).

### C2. Engine process model
- **Decision**: single-process Python engine `octapro.engine`, one reader loop on stdin, one
  worker that executes requests in order, one **poller thread** that replaces the plain
  keepalive: it sends the keepalive packet every `keepalive_interval_s` through the transport
  lock, parses the response with `parse_keepalive_knob_vol` / `parse_keepalive_source` and emits
  `event.knob` only when the value changes. A writer lock serialises stdout lines.
- **Rationale**: reuses the transport lock semantics (FR-005); events for free from the
  keepalive the device needs anyway.
- **Alternatives**: asyncio (more code, pyusb is blocking anyway); keeping `start_keepalive()`
  and polling separately (doubles traffic).

### C3. HID-layer transport (`hid` kind)
- **Decision**: new `HidLayerTransport` (`src/octapro/transport/oshid.py`, `KeepaliveMixin`) with
  two OS backends behind a small `HidBackend` protocol (`enumerate()`, `open(path)`,
  `write_output(bytes257)`, `get_input(257) -> bytes`, `close()`):
  - `oshid_linux.py`: walk `/sys/class/hidraw/*/device/uevent`, match `HID_ID=0003:00008888:00001234`,
    then read `/sys/class/hidraw/*/device/report_descriptor` and pick the one whose first bytes
    declare usage page `0xFF00` (`06 00 ff`); `os.open(O_RDWR)`, `os.write(b"\x00"+payload)`,
    `fcntl.ioctl(fd, HIDIOCGINPUT(257), buf)` with `buf[0]=0`; timeout via `select`-free blocking
    ioctl guarded by the 1 s device timeout of the shim/kernel (`EIO`/`ETIMEDOUT` → `TransportTimeout`).
  - `oshid_windows.py`: ctypes on `setupapi.dll` (`SetupDiGetClassDevsW`,
    `SetupDiEnumDeviceInterfaces`, `SetupDiGetDeviceInterfaceDetailW`) and `hid.dll`
    (`HidD_GetHidGuid`, `HidD_GetAttributes`, `HidD_GetPreparsedData`, `HidP_GetCaps`,
    `HidD_SetOutputReport`, `HidD_GetInputReport`, `HidD_FreePreparsedData`), `kernel32.CreateFileW`.
    Match VID/PID and caps `UsagePage == 0xFF00` and `OutputReportByteLength == 257`; fall back
    to `mi_04` in the path. DLLs loaded via `getattr(ctypes, "WinDLL")` only on `win32` so mypy
    and tests stay clean on Linux/macOS.
  - The transport strips the leading report-ID byte from the 257-byte input and returns 256 bytes
    (same shape as `HidTransport.transact`), sends session-open on `open()`.
- **Selection**: `TransportKind` becomes `usb | ble | hid`; `--transport hid` on the CLI and
  `config set-transport hid`; `transport="hid"` in the engine's `device.connect`. Default stays
  `usb`. Windows config path: `%APPDATA%\octapro\config.json`.
- **Tests**: offline, with a fake backend object (records writes, serves canned inputs) for the
  transport, and with monkeypatched sysfs (tmp_path tree) and a fake ioctl for the Linux backend;
  the Windows backend is tested through an injected fake `HidDll`/`SetupApi` facade so the
  matching and buffer logic run on Linux CI.
- **Alternatives**: `hidapi` Python wheel (no `send_output_report`; `write()` goes to the
  interrupt-OUT path that interface 4 does not have); `hid` crate in a Rust helper (contradicts
  the deferred Rust port).

### C4. Fake transport (`fake` kind, engine/testing only)
- **Decision**: `src/octapro/transport/fake.py` — an in-memory amp: serves the session-open ack,
  keepalive echo and READ_BLOCK responses from a small JSON fixture shipped in the package
  (`src/octapro/transport/fake_device.json`, generated once from `docs/replay_table.json` by a
  test-checked script), and patches its stored channel blocks on EQ band / gain / mute / phase /
  HPF / LPF / master writes so reads reflect writes. Selectable only via an explicit override
  (`--transport fake`, `device.connect {"transport":"fake"}`), never saved to config.
- **Rationale**: engine golden tests, shell/prototype development and UI screenshots off-VM
  without any device or root.
- **Alternatives**: test-only fake in `tests/` (cannot be used by the frozen engine for UI dev).

### C5. Engine packaging
- **Decision**: PyInstaller **one-dir** build (`app/engine/octapro-engine.spec`, entry
  `octapro.engine.__main__:main`), excluding `bleak`, `typer`, `scapy`, `capstone`, `pefile` and
  test modules; PyInstaller pinned in a new `freeze` dependency group (not installed by plain
  `uv sync`). Linux build runs in the VM (Debian 13) for the measured artefact; Windows build runs
  under wine with Windows CPython 3.11 (x64) + PyInstaller in a dedicated wine prefix. One-file
  mode is measured once for comparison only.
- **Rationale**: one-dir measured 0.2 s start (one-file unpacks on every launch); excluding the
  research dependencies keeps the size near or below the measured 30 MB.
- **Measurement**: `app/engine/measure.py` → `metrics/engine-<os>.json` with `size_disk_bytes`,
  `size_tgz_bytes`, `first_reply_ms` (median of 5 cold-ish runs of `engine.hello`), `rss_kb`.

### C6. Shared Rust code
- **Decision**: a Cargo workspace at `app/Cargo.toml` with:
  - `app/crates/engine-client`: spawns the engine (`std::process`), JSON-RPC line client (ids,
    pending map, timeouts), event channel, **restart-once** policy, version check, and a
    **coalescing writer** for `eq.set_band` (latest value wins per `(ch, band)`, at most one send
    per 33 ms per key, final value always flushed on release). Used by both shells.
  - `app/crates/eq-math`: response curve (RBJ peaking biquads at fs = 48 kHz, HPF/LPF magnitude for
    LR/Bessel/Butterworth orders 1..8) and log-axis mapping; used by the Slint prototype.
- **Rationale**: identical engine behaviour and throttling in both prototypes, tested once.
- **Alternatives**: Tauri `plugin-shell` sidecar API (Tauri-only; Slint would need a second client).

### C7. Response-curve maths and golden vectors
- **Decision**: Python reference `src/octapro/protocol/response.py` (pure, offline-tested) is the
  canonical implementation; `scripts/gen_eq_golden.py` writes `app/shared/golden/eq_curve.json`
  (a set of band/crossover configurations × 200 log-spaced frequencies → dB). The TS module
  (`app/tauri/src/eq-math.ts`) and the Rust crate (`eq-math`) are tested against that file
  (tolerance 0.01 dB). Assumption: DSP sample rate 48 kHz (the board's DSP is an ADAU1452-class
  part; recorded as an assumption, not a protocol claim). Linkwitz-Riley of odd order (6/18/30/42
  dB/oct) is drawn as Butterworth of that order (documented approximation; the device's exact
  behaviour is unverified).
- **Alternatives**: computing the curve in the engine (an RPC per redraw — too slow for drag).

### C8. UI geometry contract (makes the harness deterministic)
- **Decision**: both prototypes use the same fixed default window (1280×800), the same graph
  rectangle and axis mapping, the same badge position, and the same colours, defined once in
  `app/shared/layout.json` and documented in [contracts/eq-graph-ui.md](./contracts/eq-graph-ui.md).
  The harness computes band point positions from the band values with the same mapping.
- **Rationale**: xdotool needs pixel coordinates; keyboard focus is flaky in the VM, so the
  scenarios are mouse-first.

### C9. Prototype A — Tauri 2 web UI
- **Decision**: `app/tauri/` = Vite + TypeScript (no UI framework), canvas 2D for the graph (one
  `<canvas>` with device-pixel-ratio scaling; points hit-tested in JS), plain HTML/CSS for badge,
  channel selector and numeric fields; `src-tauri/` uses `engine-client` and exposes two Tauri
  commands (`engine_call`, `eq_set_band_coalesced`) and forwards engine events as Tauri events.
  Engine shipped as a bundle **resource directory** `engine/` (one-dir build), resolved next to the
  executable at runtime; env `OCTAPRO_ENGINE` overrides the path (dev/harness). Checks:
  `npm run typecheck` (tsc --noEmit), `npm test` (vitest), `cargo clippy -D warnings`, `cargo test`.
- **Linux runtime notes**: WebKitGTK 4.1; under Xvfb set `WEBKIT_DISABLE_DMABUF_RENDERER=1` and
  `LIBGL_ALWAYS_SOFTWARE=1`.

### C10. Prototype B — Slint native
- **Decision**: `app/proto-slint/` = Rust binary with `.slint` UI; the graph is drawn with Slint
  `Path` elements whose commands are generated in Rust from `eq-math` (curve polyline) and band
  points as `TouchArea`s; software renderer (`renderer-software`, winit backend) so it runs under
  Xvfb without GPU and gives the low-RAM configuration. Same engine-client, same layout.json.
  Checks: `cargo clippy -D warnings`, `cargo test`.
- **Licence note**: Slint royalty-free licence 2.0 (desktop allowed, attribution required) or GPLv3;
  the repo is MIT — the decision report must state this.

### C11. Metrics hooks in both prototypes
- **Decision**: env `OCTAPRO_METRICS_FILE=<path>`: the prototype appends JSON lines
  `{"t_ms":…, "event":"ready"}` after the first graph draw with device data, and
  `{"event":"frames","count":…, "window_ms":…}` once per second while a drag is in progress.
  Process-tree RSS/CPU is sampled from `/proc` by the harness (shell + WebKit helper processes +
  engine).

### C12. VM harness
- **Decision**: all app builds, app checks and all scenarios run **inside the local QEMU VM**
  (Debian 13, existing image in the local-only `vendor/vm/`), driven from the host by scripts in
  `app/vm/`. Host stays clean (no system packages installed on the host). Config by env with local
  defaults: `OCTAPRO_VM_DIR` (default `vendor/vm`), `OCTAPRO_VM_SSH_CONFIG`
  (`$OCTAPRO_VM_DIR/ssh_config`), `OCTAPRO_VM_HOST` (the alias in that ssh config). Outputs to the
  git-ignored `app/vm/out/<run-id>/<scenario>/` (screenshots `NN-step.png`, `shim.log`,
  `packets.txt`, `summary.json`, metrics JSON).
- **Known gotchas carried over** (from the earlier vendor-app diff session): start Xvfb first
  (`:99`, 1600×1000×24), start the shim as root **with the project venv's python** (then the
  `scapy` import in `pair_pcap_requests_responses.py` resolves; otherwise a stub `scapy/all.py`
  is needed on its path), never pre-create the shim log under `/tmp` (root cannot write a
  user-owned file there; the harness writes it under the run folder and deletes stale copies),
  `chmod 666 /dev/hidraw*` after the node appears, keyboard focus is flaky (click into the target
  first, prefer mouse actions, `xdotool windowactivate --sync`).
- **Never** run the shim on the host; never touch other VMs on the host; the harness only
  starts/stops the QEMU process it started (own pidfile).
- **VM sizing**: 2 vCPU, 4 GiB RAM (Rust builds), one heavy job at a time; disk image is 16 GiB
  virtual (enough for rustup + node + two release targets; `cargo clean` between prototypes if
  free space < 3 GiB).
- **Packages installed in the VM** (needs network from the VM; if absent → `needs-owner`):
  apt `build-essential pkg-config curl file libssl-dev libwebkit2gtk-4.1-dev librsvg2-dev
  libxdo-dev libfontconfig1-dev libxkbcommon-dev libxkbcommon-x11-dev libx11-xcb-dev
  libwayland-dev xvfb xdotool imagemagick xterm nodejs npm wine wine64 python3-venv rsync`;
  user-local `rustup` (stable) and `uv`; Windows CPython 3.11 x64 installer from python.org into
  the wine prefix `~/.wine-engine` (win64).

### C13. Packet comparison
- **Decision**: `app/vm/check_packets.py` runs `scripts/diff_app_capture.py` on the scenario's shim
  log and fails on any MISMATCH or NO-BUILDER for write packets; then checks the scenario's
  expectations file (`app/vm/scenarios/<name>.expect.json`: e.g. "last EQ packet for ch1 band 12
  has gain within ±0.5 dB of +3.0 and freq/Q unchanged"). Its pure logic lives in
  `app/vm/packetcheck.py` with offline pytest tests in `tests/test_vm_packetcheck.py` (the test
  adds `app/vm` to `sys.path`).

### C14. Decision report
- **Decision**: `app/vm/report.py` renders `specs/001-desktop-app-foundation/decision-report.md`
  tables from the metrics JSON files; the narrative (faithfulness, build effort, risks,
  recommendation, question to the owner) is written by the implement agent. Screenshots stay in
  the git-ignored output folder and are referenced by relative path; the root agent shows them to
  the owner.

### C15. Things recorded as unverified
- Windows `hid.dll` path on real Windows with real hardware (only wine + emulator here).
- DSP sample rate (48 kHz) and odd-order LR curves used for drawing.
- macOS build of shell/prototypes (steps documented only).
