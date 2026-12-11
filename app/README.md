# OctaPro desktop app (feature 001, prototype)

Foundation for a fast, small desktop app for the OctaPro 8.2 / SP601 DSP amplifier. The Python
core runs as a packaged sidecar "engine" (JSON-RPC 2.0 over stdio); two UI prototypes (Tauri +
web canvas, and Slint) draw the EQ graph and are compared in a decision report.

Design documents: `specs/001-desktop-app-foundation/` (spec, plan, research, data model,
contracts, tasks).

- Built for Linux, macOS and Windows; **tested on Linux only**.
- Builds are unsigned (no signing, no notarisation).
- Verification runs against the emulated amp (`scripts/uhid_shim.py`) in a local QEMU VM; see
  `app/vm/*.sh`. The emulator is stateful (writes show up on the next read, shared model
  `src/octapro/transport/amp_state.py`; `--stateless` on the shim restores the static replay;
  scenario `emulator-state` proves it). Output (screenshots, logs, metrics) goes to the git-ignored `app/vm/out/`.

## Layout

```text
app/
  engine/        PyInstaller spec + build.sh, smoke_client.py (stdlib), measure.py
  crates/        engine-client (JSON-RPC client, restart-once, coalescing), eq-math (curve + axis)
  tauri/         prototype A: Vite + TypeScript canvas UI, src-tauri shell
  proto-slint/   prototype B: Slint UI (software renderer)
  shared/        layout.json (geometry/colour contract), golden/eq_curve.json (curve vectors)
  vm/            VM harness: scenarios, helpers, build/measure/report scripts
```

## Prerequisites (host)

All builds run on the host with user-space tools; the VM only runs the emulated amp, wine, and
the already-built binaries.

- `uv` (Python 3.11), `node` 22+ with `npm`, Rust stable via `rustup` (user space).
- Linux system packages for the Tauri build: `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev
  libxdo-dev libssl-dev pkg-config build-essential`; for Slint: `libfontconfig1-dev
  libxkbcommon-dev libxkbcommon-x11-dev libx11-xcb-dev`.
- VM runtime libraries (`libwebkit2gtk-4.1-0 libgtk-3-0 librsvg2-2`) are installed by
  `app/vm/doctor.sh --install`.

## Common commands

```bash
app/engine/build.sh                  # frozen engine -> app/engine/dist/octapro-engine/
app/vm/check.sh                      # cargo fmt/clippy/test + npm ci/typecheck/test
app/vm/build.sh engine|tauri|slint   # host builds, then app/vm/push-artifacts.sh (tar over ssh)
app/vm/vm.sh start                   # boot the existing VM (no-op if it answers)
app/vm/run-scenario.sh <name>        # one scenario -> app/vm/out/<run_id>/<name>/
app/vm/run-all.sh                    # every scenario + summary.md
app/vm/measure.sh engine             # SC-002 numbers -> app/vm/out/metrics/engine-linux.json
app/vm/assert_untracked.sh           # nothing under app/vm/out/ may be tracked
```

Environment: `OCTAPRO_VM_DIR`, `OCTAPRO_VM_SSH_CONFIG`, `OCTAPRO_VM_HOST` (host side);
`OCTAPRO_ENGINE` (engine path override), `OCTAPRO_TRANSPORT` (`usb` default, `hid` for the Linux
HID layer, `fake` for development without a device), `OCTAPRO_METRICS_FILE` (prototype metric
lines) for the apps.

## VM gotchas

Start Xvfb first (`:99`, 1600x1000x24); never pre-create the shim log under `/tmp`; run
`chmod 666 /dev/hidraw*` after the node appears (the scenarios do); the original app must be
clicked on its badge once to connect; keyboard focus is flaky, so scenarios are mouse-first.
Under Xvfb the Tauri shell needs `WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`.

## CI

`.github/workflows/app-build.yml` builds the engine, prototype A and prototype B on
`ubuntu-22.04`, `macos-latest` and `windows-latest` and uploads the outputs. It **builds only**:
no tests, no scenarios, no signing. The macOS and Windows jobs are untested, and the Windows
engine cannot reach an amp until follow-up F-005 (a Windows `hid.dll` transport) exists. The
workflow is checked locally with a pinned `actionlint` release (not vendored) and a text-level
test (`tests/test_app_build_workflow.py`); its first real run is the first approved push.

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
