# OctaPro desktop app

Foundation for a fast, small desktop app for the OctaPro 8.2 / SP601 DSP amplifier. The Python
core runs as a packaged sidecar "engine" (JSON-RPC 2.0 over stdio); the UI is a Tauri + web
window. Feature 001 compared a Tauri and a Slint prototype; the Slint prototype is removed and
`specs/001-desktop-app-foundation/decision-report.md` is kept as history of that decision.

Design documents (spec, plan, research, data model, contracts, tasks): `specs/001-desktop-app-foundation/`
(foundation, engine, emulator, VM harness), `specs/002-main-mixer-screen/` (main mixer window) and
`specs/003-app-dialogs/` (route matrix, option menu, bridge, presets and other dialogs).

- Built for Linux, macOS and Windows; **tested on Linux only**.
- Builds are unsigned (no signing, no notarisation).
- Verification runs against the emulated amp (`scripts/uhid_shim.py`) in a local QEMU VM; see
  `app/vm/*.sh`. The emulator is stateful (writes show up on the next read, shared model
  `src/octapro/transport/amp_state.py`; `--stateless` on the shim restores the static replay;
  scenario `emulator-state` proves it). Output (screenshots, logs, metrics) goes to the git-ignored `app/vm/out/`.

## What the window does (feature 002)

One fixed 1200 x 700 window laid out like the vendor's main window (geometry in
`shared/layout.json`, artwork drawn by this project): top bar (connection button, device and
source selectors), 31-band EQ with graph, table and sliders, HPF/LPF panels, ten channel strips
with Main, link row and the car / delay panel. It connects by itself, retries every 2 s unless you
disconnected with the button, and ignores input while disconnected.

## Behaviour like the original (feature 004)

Drop-down popups open directly under the combo (24 px rows, opaque, hover-only highlight) and work
from the keyboard (Up/Down on the closed combo write at once; open: Up/Down/Home/End/PageDown, Return,
Escape). Pressing a fader or slider focuses its value box; Up/Down and the wheel step 0.1 in the box
unit (delay: one 48 kHz sample), a click on a fader track steps toward the click, Left/Right walk the
EQ bands. HPF OFF = 19.6 Hz, LPF OFF = 20600 Hz, linear filter sliders, HPF and LPF clamp against each
other. Links follow the original (leader entry, dissolve rules, gain mirrored with the CMD 0x2c bulk
packet, EQ/filters mirrored in the UI only, speaker combos locked). Deliberate differences are
listed in `shared/layout.json` `deliberate_differences`. Details: `specs/004-ui-behaviour-fixes/`.

## Dialogs and the route matrix (feature 003)

Route toggles a 14 x 10 routing matrix in place of the EQ and filter panels (type a level 0..100 into
a cell; the IN-1..IN-6 columns follow the low source). Option opens the menu: Sensitivity (6/20/36 V),
Noise gate threshold (Get / Set / ON-OFF; the threshold is factory-locked, change it with care),
Firmware Version and Software Version; Language shows English only. **Factory Reset is shown but
permanently disabled** - the app never sends it. Bridge joins CH7 and CH8. Save and Call write or
recall the six built-in presets M1..M6 and export / import `.dat` preset files through the system
file dialog (`tauri-plugin-dialog`; the only extra permissions are the dialog's save/open and the
documents-folder lookup). EQ RST asks whether to reset the current channel or all of them.

Session-only states (no read-back on the amp, restored to defaults on every connect): bridge,
input sensitivity, noise-gate ON/OFF, as well as the 002 ones below.

Limitations: PEQ is drawn but inactive; EQ bypass, master mute, the high source, link groups, delay unit and the
sensitivity have no read-back on the amp, so they are session-only states (research.md C8);
macOS and Windows are build-only (untested); the Windows engine cannot reach an amp yet.

Try it without a device: `OCTAPRO_TRANSPORT=fake OCTAPRO_ENGINE=app/engine/dist/octapro-engine/octapro-engine
npm --prefix app/tauri run tauri dev`.

## Layout

```text
app/
  engine/        PyInstaller spec + build.sh, smoke_client.py (stdlib), measure.py
  crates/        engine-client (JSON-RPC client, restart-once, coalescing)
  tauri/         Vite + TypeScript web UI, src-tauri shell
  shared/        layout.json (geometry/colour contract), golden/eq_curve.json (curve vectors)
  vm/            VM harness: scenarios, helpers, build/measure/report scripts
```

## Prerequisites (host)

All builds run on the host with user-space tools; the VM only runs the emulated amp, wine, and
the already-built binaries.

- `uv` (Python 3.11), `node` 22+ with `npm`, Rust stable via `rustup` (user space).
- Linux system packages for the Tauri build: `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev
  libxdo-dev libssl-dev pkg-config build-essential`.
- VM runtime libraries (`libwebkit2gtk-4.1-0 libgtk-3-0 librsvg2-2`) are installed by
  `app/vm/doctor.sh --install`.

## Common commands

```bash
app/engine/build.sh                  # frozen engine -> app/engine/dist/octapro-engine/
app/vm/check.sh                      # cargo fmt/clippy/test + npm ci/typecheck/test
app/vm/build.sh engine|tauri         # host builds, then app/vm/push-artifacts.sh (tar over ssh)
app/vm/vm.sh start                   # boot the existing VM (no-op if it answers)
app/vm/run-scenario.sh <name>        # one scenario -> app/vm/out/<run_id>/<name>/
app/vm/run-all.sh                    # every scenario + summary.md
app/vm/measure.sh engine             # SC-002 numbers -> app/vm/out/metrics/engine-linux.json
app/vm/measure.sh app                # SC-003..005 numbers -> app/vm/out/metrics/app.json
app/vm/assert_untracked.sh           # nothing under app/vm/out/ may be tracked
```

Environment: `OCTAPRO_VM_DIR`, `OCTAPRO_VM_SSH_CONFIG`, `OCTAPRO_VM_HOST` (host side);
`OCTAPRO_ENGINE` (engine path override), `OCTAPRO_TRANSPORT` (`usb` default, `hid` for the Linux
HID layer, `fake` for development without a device), `OCTAPRO_METRICS_FILE` (metric lines), `OCTAPRO_LAYOUT_DUMP` (writes the layout dump the
fidelity check reads), `OCTAPRO_UI_REF` (local directory with the original's reference
screenshots, never committed).

## VM gotchas

Start Xvfb first (`:99`, 1600x1000x24); never pre-create the shim log under `/tmp`; run
`chmod 666 /dev/hidraw*` after the node appears (the scenarios do); the original app must be
clicked on its badge once to connect; keyboard focus is flaky, so scenarios are mouse-first.
Under Xvfb the Tauri shell needs `WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`.

## CI

`.github/workflows/app-build.yml` builds the engine and the Tauri app on
`ubuntu-22.04`, `macos-latest` and `windows-latest` and uploads the outputs. It **builds only**:
no tests, no scenarios, no signing. The macOS and Windows jobs are untested, and the Windows
engine cannot reach an amp until follow-up F-005 (a Windows `hid.dll` transport) exists. The
workflow is checked locally with a pinned `actionlint` release (not vendored) and a text-level
test (`tests/test_app_build_workflow.py`); its first real run is the first approved push.

## Releases

Pushing a tag `app-vX.Y.Z[-alpha.N]` runs `.github/workflows/app-release.yml`: it builds the engine
and the Tauri app on Linux, macOS and Windows and publishes one GitHub Release with every installer
(AppImage, deb, rpm, dmg, msi, NSIS exe) plus `SHA256SUMS.txt`. A tag with a `-` suffix is a
pre-release. The CLI wheel keeps its own `vX.Y.Z` tag and `release.yml`. Running the workflow by
hand (`workflow_dispatch`) builds and uploads workflow artifacts but never publishes.

The binaries are unsigned (no Apple notarisation, no Windows code signing) and the app is alpha:
tested against the emulated amp only. The installer file names carry the Tauri version from
`tauri.conf.json`, not the tag suffix.

## Follow-ups (see plan.md)

Windows HID transport (F-005), signing and notarisation, macOS USB/Bluetooth permission
plumbing, a udev rule for the packaged Linux app.

## Deviations from the first plan

- **Builds run on the host, not in the VM.** The VM only receives built artefacts and runs them
  (`app/vm/push-artifacts.sh` copies them with tar over ssh) because compiling there was too slow
  and too large for its disk. Host and guest are both Debian 13, so the binaries run unchanged.
- **Text-window screenshots.** Terminal-only scenarios (`engine-linux`) screenshot a small
  window that shows the command output (`app/vm/termwin.sh`) instead of a real application window.
- **No window manager in the guest.** Scenarios give the toolkit keyboard focus with
  `xdotool windowfocus`, close windows by sending `WM_DELETE_WINDOW` (`app/vm/wm_close.py`), and
  spend the first click (dropped by winit) on an inert spot.
