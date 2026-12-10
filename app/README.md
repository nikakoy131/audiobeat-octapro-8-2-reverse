# OctaPro desktop app (feature 001, prototype)

Foundation for a fast, small desktop app for the OctaPro 8.2 / SP601 DSP amplifier. The Python
core runs as a packaged sidecar "engine" (JSON-RPC 2.0 over stdio); two UI prototypes (Tauri +
web canvas, and Slint) draw the EQ graph and are compared in a decision report.

Design documents: `specs/001-desktop-app-foundation/` (spec, plan, research, data model,
contracts, tasks).

- Built for Linux, macOS and Windows; **tested on Linux only**.
- Builds are unsigned.
- Verification runs inside the local QEMU VM against the emulated amp (`scripts/uhid_shim.py`);
  see `app/vm/*.sh`. Output (screenshots, logs, metrics) goes to the git-ignored `app/vm/out/`.

Harness usage is documented further below as the scripts land.
