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

## Connecting (feature 009)

The top bar tells the truth about the connection (details: `specs/009-connection-ux/contracts/
connection-ux.md`; every table lives in `tauri/src/connui.ts`).

**Button.** red `Connect` = not connected (a quiet USB search runs every 2 s without a visible
`Connecting...`); amber `Connecting...` / `Connecting (N)` = an attempt is running, click to stop;
green `Connected`, click to disconnect. The status box next to the logo says why in at most 16
characters (`No amp found`, `Bluetooth off`, `BT not allowed`, `Link lost`, `Stopped`, ...); the
tooltip has the full sentence.

**Device box.** `USB1`..`USBn` (counted without connecting), `No USB` with `USB (none found)`
when nothing is plugged in, `BT <name>` for the saved Bluetooth amp, and `Bluetooth...`, which opens
the Connection dialog and scans at once. Picking an entry connects to it.

**Bluetooth scan.** Amplifiers are listed bold; other devices (headphones, phones, unnamed
advertisers) are hidden until `Show all` is ticked, then shown dimmed. Rows are de-duplicated and
ordered stably (OctaPro, then by signal); more than six scroll with the wheel or the arrow keys
(`(1-6 of N)` in the message line). While scanning the dialog counts the seconds; after the scan
time plus three seconds it says it is waiting for the permission prompt (macOS) or that the scan
takes longer than expected. Errors show a sentence plus a help text for the operating system:
- macOS: System Settings > Privacy & Security > Bluetooth > OctaPro; when started from a Terminal
  the permission belongs to the Terminal app; a build that is only ad-hoc signed may be asked again
  after an update. Quit and reopen the app after changing the permission.
- Linux: `systemctl status bluetooth`, `bluetoothctl power on`, the `bluetooth` group / polkit.
- Windows: Settings > Privacy & security > Radios, Settings > Bluetooth & devices.

**Start-up.** With `OCTAPRO_TRANSPORT` set the app retries without limit (developer use). A saved
Bluetooth amp is tried three times, then the button stays `Connect`; without a saved amp nothing
is tried and `Connect` opens the scan view. USB retries quietly until an amp appears.

**VM and tests.** `OCTAPRO_BLE_KIND=ble-sim` scans the simulator while on USB;
`OCTAPRO_BLE_SIM_SCAN=<mode>[,prompt_ms=N]` selects the simulated scan (`list`, `crowded`, `others`,
`empty`, `adapter_off`, `no_adapter`, `permission_denied`, `restricted`, `unavailable`).

**Not verified on hardware:** the macOS permission wording and wait threshold (research R10), the
macOS Terminal-launch and re-prompt notes, and the BlueZ / Windows help texts are written from
documentation and the simulator; no real radio, Mac or amp was available.

## Bluetooth (feature 007)

The app can talk to the amp over Bluetooth LE as well as USB, on Linux, macOS and Windows (on
Windows this is the way to connect at all: there is no Windows USB transport yet). The engine
carries the same protocol over the amp's GATT bridge (`bleak`, frozen into the engine).

**Connect.** Option > Connection... (or click the link indicator): tick Bluetooth, Scan, pick the
amp (rows show name and signal; the saved one is marked "last used"), Connect. The choice is saved
in the per-user config and used at the next start. Forget clears the saved amp; Copy log puts the
link log (packets and frame events, addresses shortened) on the clipboard for field reports.

**Per OS.**
- Linux: BlueZ must be running (`bluetoothd`) with an adapter switched on; the user needs access to
  the system D-Bus (normal desktop session).
- macOS: the first scan asks for Bluetooth permission (the app's Info.plist carries the usage
  text); if it was denied, allow OctaPro under System Settings > Privacy & Security > Bluetooth.
- Windows: Settings > Privacy & security > Bluetooth / Radios must allow desktop apps; pair
  nothing in advance, the app scans by itself.

**Link indicator (top row).** `Bluetooth: good link 180 ms` / `slow link` / `very slow link`
(round trip of the slower of writes and block reads), `no reply for 12 s` (red pill), `reconnecting
(attempt N)`, plus `N changes pending`. Over USB it appears only at slow or worse. Bluetooth is
about 50 times slower than USB, so the app sends the newest value of a control only after the
previous one was acknowledged; controls with an unapplied change are dimmed with a dotted outline,
a change that fails gets a solid outline, the amp's real value is read back and the status line
says `Not applied: CH2 gain (timeout)`. Over Bluetooth every edited channel is read back once after
1 s of quiet and corrected if the amp disagrees (`Amp shows CH2 gain -7.0 dB`). After a lost link
the last edits are replayed once it is back (within 60 s). Channels load one by one after a
connect (`Reading n/10`).

**Simulation (no hardware).** `OCTAPRO_TRANSPORT=ble-sim` runs a simulated amp with fixed fake
devices; `OCTAPRO_LINK_SIM="latency_ms=3000,jitter_ms=900,drop=0.05,seed=1"` (or `--link-sim`)
adds latency, jitter and drops to `fake`, `hid` and `ble-sim` (refused for real `usb`/`ble`).

**Not verified on hardware:** the whole Bluetooth path (timeouts, 80 ms pacing, master-read
heartbeat, write completion on the acknowledgement) is proven on the simulator and with a stubbed
`bleak` only; the macOS permission prompt and the Windows backend are proven by the CI self-test
(backend importable), not on a real adapter. See specs/007-app-bluetooth/research.md R11.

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

- `uv` new enough to know CPython 3.15 final (`uv self update`; the repo pins Python 3.15 in
  `.python-version`, install it with `uv python install`), Node 26 (LTS) with `npm`, Rust stable
  via `rustup` (user space).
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

`.github/workflows/app-build.yml` builds exactly what the release builds, on `ubuntu-26.04`,
`macos-latest` and `windows-latest`: the frozen engine (PyInstaller), the Tauri bundles
(Linux AppImage/deb/rpm, macOS dmg) or, on Windows, the portable exe with the engine embedded
(`tauri build --no-bundle --features embedded-engine`). It then runs the **engine self-test** and
the file-name collector (`app/ci/collect_release.py`, no tag check) and uploads the result as
`app-<os>` (plus the frozen engine as `engine-<os>`). It has no test suites, no scenarios and no
signing. Triggers: `push` to `master` (paths filter), `pull_request` (paths filter) and
`workflow_dispatch`, so a PR commit runs it once; use `workflow_dispatch` for a branch without a
PR. `ci.yml` (ruff, mypy, pytest on Python 3.15, `ubuntu-26.04` + `macos-latest`) follows the same
trigger rule. The Windows engine cannot reach an amp until follow-up F-005 (a Windows `hid.dll`
transport) exists.

The self-test (`octapro-tauri --engine-selftest`) runs before any window opens: it resolves and
starts the engine, calls `engine.hello`, connects the `fake` transport and shuts down; exit 0 =
ok, and a JSON report goes to stderr and to the file named by `OCTAPRO_SELFTEST_REPORT`. On
Windows CI the exe is copied alone into an empty directory and run twice with a fresh
`OCTAPRO_ENGINE_CACHE`: run 1 must report `engine_source=embedded, extracted=true`, run 2
`extracted=false`. Linux and macOS run it once with `OCTAPRO_ENGINE` set to the frozen engine.

Workflows are checked locally with a pinned `actionlint` release (not vendored) and text-level
tests (`tests/test_workflows_common.py`, `test_app_build_workflow.py`,
`test_app_release_workflow.py`).

## Releases

Pushing a tag `app-vX.Y.Z[-alpha.N]` runs `.github/workflows/app-release.yml`: it builds the same
files as app-build (with the collector's tag check) and publishes one GitHub Release holding

- `OctaPro_<version>_linux-x64.AppImage`, `.deb`, `.rpm`
- `OctaPro_<version>_macos-arm64.dmg`
- `OctaPro_<version>_windows-x64.exe` (portable, no installer)
- `SHA256SUMS.txt`

A tag with a `-` suffix is a pre-release. The CLI wheel keeps its own `vX.Y.Z` tag and
`release.yml`. Running the workflow by hand (`workflow_dispatch`) builds and uploads workflow
artifacts but never publishes. `<version>` is the one in `tauri.conf.json`; the collector refuses
a tag whose version differs. Bump the version in all declarations at once
(`tests/test_app_version.py` checks they agree).

The Windows and Linux binaries are unsigned, the macOS app is ad-hoc signed (no Apple Developer
ID, no notarisation), and the app is alpha: tested against the emulated amp only.

**macOS first start (feature 008).** `app/ci/sign_macos.py` signs every nested Mach-O of the frozen
engine, then the bundle (identity `-`, no certificate), and builds the dmg; CI then mounts the dmg,
copies the app out, marks it quarantined like a browser download, runs `codesign --verify --deep
--strict` and the engine self-test. An ad-hoc app is still not notarised, so Gatekeeper blocks the
first start of a download. Either drag OctaPro to Applications, try to open it once, then System
Settings > Privacy & Security > "Open Anyway"; or run
`xattr -dr com.apple.quarantine /Applications/OctaPro.app` before the first start. (Right-click >
Open no longer works on current macOS.) The "is damaged and can't be opened" message of
`app-v0.2.0-alpha.1` came from a bundle without a sealed signature (specs/008-macos-signing/
research.md); whether 0.2.1 is clean on a real Mac is only proven by running it there.

**USB libusb (feature 008).** The engine uses the `libusb-package` wheel (libusb for Linux, macOS
arm64/x86_64 and Windows; the library is LGPL-2.1, loaded dynamically). The macOS dmg and the
Windows exe bundle it, so no Homebrew libusb is needed. The Linux deb/rpm/AppImage keep using the
system libusb-1.0 (`libusb-1.0-0`). A missing libusb is reported as `USB library missing`, not as
"no amp". On Windows libusb additionally needs a WinUSB driver bound to the amp (for example via
Zadig); a Windows HID transport is a separate future feature, so Windows cannot reach the amp yet.

**Windows portable exe.** One file. The frozen engine is embedded in it and unpacked on first
start to `%LOCALAPPDATA%\OctaPro\engine\<version>-<hash>\` (override with
`OCTAPRO_ENGINE_CACHE`; falls back to the temp directory when that is not writable); later starts
reuse it and directories of older versions are removed best-effort. To remove everything delete
`%LOCALAPPDATA%\OctaPro`. Requirements and limits: the Microsoft Edge WebView2 runtime
(preinstalled on Windows 11 and current Windows 10, otherwise
<https://developer.microsoft.com/microsoft-edge/webview2/>); the exe is unsigned, so SmartScreen
shows "Windows protected your PC" ("More info", "Run anyway"); an antivirus product may flag the
extracted `octapro-engine.exe` (it is a PyInstaller build, nothing is packed or obfuscated), in
which case restore it from quarantine or compare the exe with `SHA256SUMS.txt`.

**Linux.** Builds are made on Ubuntu 26.04 (glibc 2.43, webkit2gtk 2.52) and target 2026-era
distributions (Ubuntu 26.04, Fedora 44 or newer). Ubuntu 24.04, Debian 13 and older may refuse to
run them; build from source there. USB access needs libusb and a udev rule.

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
