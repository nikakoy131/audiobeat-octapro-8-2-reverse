# Decision report: web (Tauri) or Slint for the desktop app

Status: prepared for the owner. Nothing here has been pushed. The numbers come from the local
QEMU VM harness (Linux guest, Xvfb 1600x1000, software rendering, emulated amp). The real amp was
never connected. Prototype A is Tauri 2 with a Vite + TypeScript canvas UI; prototype B is Slint
1 with the winit software renderer. Both talk to the same frozen Python engine over the same
JSON-RPC protocol and use the same `layout.json` geometry and the same golden EQ curves.

## Recommendation

**Pick prototype A (web UI in Tauri) unless the 395 MiB resident memory or the WebKitGTK runtime
dependency is a deal breaker; pick B (Slint) if footprint and a single native binary matter more
than the large pool of web UI components.** On the measured Linux numbers the two meet the same
targets (30 fps drag, start under 3 s, zero release-to-packet delay, idle CPU about 1 %), so the
choice is not decided by speed. It is decided by:

- footprint: B uses about 46 MiB for the whole process tree (engine included) against about
  395 MiB for A, and ships one 12.8 MB binary against a 4.6 MB binary plus system WebKitGTK
  (15.8 MB `.deb`);
- UI work to come: the full app (ten channel strips, routing matrix, dialogs, delay panel) is a
  lot of ordinary form UI, where the web stack is faster to write and easier to hand to
  contributors; Slint needed several fixes even for one graph and four text fields (see
  "Faithfulness" and "Risks");
- licence: Tauri is permissive; Slint needs a decision from the owner (see "Licences").

The recommendation is a judgement, not a measurement. It is the owner's call (question at the
end).

## Metrics

All values are medians or maxima as defined in `data-model.md` (Measurement). Targets are the
ones of the spec's success criteria; "n/a" means the metric has no target.

<!-- metrics:begin -->
| metric | unit | A (web) | B (Slint) | target | result | source |
|---|---|---|---|---|---|---|
| bundle_bytes | bytes | 4640328 | 12819488 | - | - | proto-slint.json, proto-web.json |
| size_disk_bytes | bytes | 27070123 | (same) | <= 40000000 | A pass | engine-linux.json |
| start_to_ready_ms | ms | 375 | 207 | <= 3000 | A pass, B pass | proto-slint.json, proto-web.json |
| rss_idle_kib | KiB | 404892 | 47132 | - | - | proto-slint.json, proto-web.json |
| rss_drag_kib | KiB | 433860 | 47448 | - | - | proto-slint.json, proto-web.json |
| cpu_idle_pct | % of one core | 0.9 | 1.3 | <= 3 | A pass, B pass | proto-slint.json, proto-web.json |
| cpu_drag_pct | % of one core | 36.9 | 25.3 | - | - | proto-slint.json, proto-web.json |
| fps_drag | fps | 35.3 | 34 | >= 30 | A pass, B pass | proto-slint.json, proto-web.json |
| release_to_packet_ms | ms | 0 | 0 | <= 100 | A pass, B pass | proto-slint.json, proto-web.json |
| build_seconds | s | 600.6 | 188 | - | - | build-times.json |
<!-- metrics:end -->

How to read them:

- Memory is the whole process tree of the app including the Python engine child (the engine alone
  is about 26 MiB). A therefore contains WebKitGTK's web and network helper processes.
- Frame rate counts UI updates per second of an actual pointer drag (40 moves, 20 ms apart, so
  the harness can drive more than 30 per second). Both prototypes follow the pointer one update
  per move; the figure shows they keep up in software rendering on 2 virtual CPUs, it is not a
  GPU benchmark.
- Release-to-packet is 0 ms for both because the coalescing writer has already sent the last
  value when the button goes up (at most one write per 33 ms; the final value is flushed on
  release if still pending). An earlier version of this metric measured the time to the next
  drag's first write (about 330 ms) and was wrong; it was fixed together with a unit test.
- The frozen engine is 27.07 MB on disk (13.5 MB compressed), first reply 214 ms (median of 5),
  RSS 26 MiB; a one-file variant is 13.6 MB but takes 433 ms to answer. Both are inside the
  limits (1000 ms, 40 MB).
- The host was heavily loaded (load average 10 to 19) during the builds, so build times are upper
  bounds.

## Screenshots

Not committed (they show the app and, for the reference, the vendor app). They are in the
git-ignored `app/vm/out/` of the working copy that ran the scenarios:

- `app/vm/out/20261211T082240Z/eq-web/01-open.png` to `10-drag12ch5.png`: prototype A, the EQ
  scenario (open, select band 12, drag it, drag band 20, wheel Q, typed gain, switch to CH5, drag two bands).
- `app/vm/out/20261211T082312Z/eq-slint/01-open.png` to `10-drag12ch5.png`: the same ten steps on B.
- `app/vm/out/20261210T152022Z/shell-connect/`: the shell connecting, going red after an unplug,
  green after replug and after an engine kill and restart (A).
- `app/vm/out/20261210T144908Z/engine-linux/01-smoke.png`: the frozen engine against the
  emulated amp (text window).
- `app/vm/out/ui-reference/`: the original vendor app (reference only, words in
  `ui-reference.md`).

## Does the curve follow the edits? (checked 2026-12-11)

A review of the CH1 screenshots noticed that after dragging band 12 to +2.9 dB at 250 Hz the
yellow curve stays flat there. This is not a drawing bug in either prototype: the emulated CH1
has a 4 kHz Linkwitz-Riley 24 dB high-pass, so at 250 Hz the response is far below the -12 dB
floor of the plot, and the flat yellow line seen is the 0 dB line, which has the same colour as
the curve. A +2.9 dB band moves the off-plot curve by exactly 2.9 dB, as the reference maths
(`test_band_edits_move_the_curve_but_a_deep_highpass_hides_them`) shows. Evidence that bands do
reach the curve:

- at 4 kHz on CH1 both prototypes draw about -9 dB (reference: -9.4 dB; -6 dB without bands
  23 to 25), so the negative bands 24 and 25 are reflected;
- on CH5, which passes 250 Hz, dragging band 12 up 3 dB raises the drawn curve at 250 Hz by
  3.0 dB (A) and 2.9 dB (B). Both scenarios now assert this by sampling the screenshot pixels
  (`app/vm/curvecheck.py`), with before and after screenshots `09-drag8.png` and
  `10-drag12ch5.png`.

A follow-up for the real app: give the curve and the 0 dB line different colours, or let the
plot show the stopband, so this does not look like a bug again.

## Faithfulness to the original (`ui-reference.md`)

Both prototypes reproduce the part the contract asks for: the flat plot (about 6 : 1), 31
numerals at their own frequency and gain, the 12 dB to -12 dB labels every 3 dB with the yellow
0 dB line, the log axis from 10.6 Hz to 28.5 kHz with the same grid, the selected band in blue
with two green Q arrows and the caption "F:..Hz. G:..dB. Q:..", the channel row below, the
readout with band stepper and Freq/Gain/Q fields, a connection badge, and a status line. The
curve includes the high-pass and low-pass slopes, read-only (FR-016); edits go to the selected
channel only.

Not copied by either prototype (outside the contract, to do in the real app): the "H" and "L"
corner markers, per-channel curve colours (one curve colour for all), the "EQ Pass" overlay
interaction (drawn when the flag is set but not toggled from the UI), the filter panels, strips,
delay panel, routing matrix, source selectors and dialogs.

Differences between A and B:

- A follows the contract's dark look, fields included. B's text fields use
  the Slint default look (light grey) because only geometry and colours of the graph are shared;
  restyling the fields is possible but is extra work.
- Positions are identical by construction (both read geometry from `layout.json` and both are
  tested against the same golden curve file to 0.01 dB); the screenshots are the place to judge
  font rendering.

## Build effort

Measured on Linux (this host, loaded):

- A: `npm ci` plus `tauri build --bundles deb`, about 10 minutes (600 s) cold, including the
  Rust dependency tree and the `.deb`. Needs Node, Rust and the WebKitGTK/GTK development
  packages. At run time the app needs `libwebkit2gtk-4.1` and GTK on the user's machine.
- B: `cargo build --release -p proto-slint`, about 3 minutes (188 s) for the first release build
  and about 2 minutes for a rebuild of the app crate. Needs Rust and X11/xkb development
  packages only. At run time it loads `libxkbcommon-x11` dynamically; when it is missing the
  program panics with a library-not-found message (found in the VM, now checked by `doctor.sh`).
- macOS and Windows: build-only jobs are in `.github/workflows/app-build.yml` (checked with
  actionlint 1.7.7). Their results are **pending the first approved push**; nothing was built or
  run on those systems. The Windows engine cannot reach an amp until the Windows HID backend
  (follow-up F-005) exists; macOS needs a decision about the HID path too.

## Licences

- Tauri 2 and its Rust dependencies: MIT or Apache-2.0, compatible with this MIT repository.
- Slint 1: offered under GPLv3, a royalty-free licence for desktop/mobile/web apps (with
  conditions such as showing attribution), and a paid commercial licence. The GPLv3 option would
  make a distributed app GPLv3; the royalty-free option has its own conditions. The text of the
  terms was not re-checked offline for this report: the owner should read the current Slint
  licence page before choosing B.
- The Python engine's dependencies (PyInstaller bootloader exception, pyusb, bleak) were not
  audited here.

## Risks

- B: the text field behaviour in Slint needed workarounds found only by running it: wheel
  events arrive twice on X11 (debounced at 40 ms), a bound `text` property stops following the
  model after the user types (fixed with a two-way binding), and one click after typing in a
  field was dropped until focus is moved on Return. Clicking elsewhere without pressing Return
  still loses one click in the VM; this was not tried under a real window manager, so it may be an
  artefact of running without one. More form UI means more of this.
- A: memory and the WebKitGTK dependency; on Linux, differences between WebKitGTK versions;
  WebView2 (Windows) and WKWebView (macOS) behave differently from WebKitGTK and were not tested.
- Both: the fps and CPU numbers are from software rendering in a VM and prove nothing about low
  end hardware; macOS and Windows are untested; signing and notarisation are not set up; the
  BLE transport is not wired into the app (the engine supports it, no UI).
- The first click after launch is dropped by winit/Slint without a window manager; the harness
  spends it on an inert spot.

## Question to the owner

Which prototype should the full app be built on: **web (Tauri) or Slint**? The deciding inputs
are the footprint difference (395 MiB against 46 MiB), the Slint licence terms and how much
form-style UI you expect to write. If you pick Slint, the first task is the licence decision; if
you pick web, the first task is a decision on the minimum WebKitGTK version to support.

## Publication check

Review of `git diff 562303f...HEAD` plus untracked files, before any push (constitution
principle I):

- Personal data: searched for names, e-mail addresses other than the `users.noreply.github.com`
  identity, home-directory paths, host names, LAN IP addresses, MAC and serial numbers. Nothing
  found. The `fwlab` name appears only as the generic default ssh alias; the ssh config file
  itself is local-only (`vendor/vm/`) and not in the diff.
- Vendor material: no vendor executables, firmware or documents in the diff (the PNG files in
  the diff are the generated app icons from our own `icon.svg`); `vendor/` is not
  added. `ui-reference.md` contains our own words and colour approximations only.
- Screenshots and logs: none committed; `app/vm/out/` is git-ignored and
  `app/vm/assert_untracked.sh` checks it.
- Wording: the word "crack" appears only in the two sentences that forbid it (constitution and
  CLAUDE.md); none in names, docs, branches or commits of this work.
- Secrets and tokens: none; the workflow uses `permissions: contents: read` and no secrets.
- Not published on purpose: all screenshots, shim logs and packet lists of the runs listed above,
  the ssh config, the actionlint binary.

## Decision

On 2026-12-11 the owner chose the **web (Tauri) UI** for the app. The Slint prototype stays in
the repository for now (not deleted); it will be removed or archived in a later change.
