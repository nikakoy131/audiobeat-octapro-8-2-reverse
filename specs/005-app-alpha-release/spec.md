# Feature 005: Alpha release of the desktop app (GitHub Release with installers)

Status: Merged (PR #19, master 1515b2f). Released as `app-v0.1.0-alpha.1`; superseded by 006.

> Superseded in part by feature 006 (release hardening): the msi/NSIS installers and the
> release file names described below were replaced by one portable Windows exe and
> `OctaPro_<version>_<os>-<arch>.<ext>` names.

## Problem

The desktop app (features 001-004) can only be built from source. Users need installers for
Linux, macOS and Windows on a GitHub Release. The CLI wheel release (`release.yml`, tags `v*`)
does not cover the app.

## Requirements

- **FR-001 Workflow.** `.github/workflows/app-release.yml` runs on tags `app-v*` and on
  `workflow_dispatch`. Matrix `ubuntu-22.04`, `macos-latest`, `windows-latest`: freeze the engine
  with PyInstaller, then `npm run tauri build`.
- **FR-002 Installers.** Each build job collects every bundle it produced from
  `app/target/release/bundle` (AppImage, deb, rpm, dmg, msi, NSIS exe) and uploads them as one
  workflow artifact per OS.
- **FR-003 Publish.** A `publish` job (tag runs only, `contents: write`, the only job that can
  write) downloads all artifacts, writes `SHA256SUMS.txt` and creates ONE GitHub Release holding
  every file. A tag containing `-` (alpha, beta, rc) is a pre-release.
- **FR-004 Dry run.** `workflow_dispatch` builds everything and keeps workflow artifacts only; it
  never publishes (the publish job is skipped unless the ref is an `app-v*` tag).
- **FR-005 Version.** The engine version comes from the tag (`app-v` stripped, passed as
  `SETUPTOOLS_SCM_PRETEND_VERSION`). Tags: `v*` = CLI, `app-v*` = app (constitution 1.1.1).
- **FR-006 Docs and test.** `app/README.md` has a "Releases" section (how to tag, what is
  published, limits). `tests/test_app_release_workflow.py` checks the workflow text offline.
- **FR-007 Approval rule.** CLAUDE.md approval section is full-auto (owner decision 2026-12-14).

## Non-goals and known limits (stated in the release notes)

- Binaries are unsigned: no macOS notarisation, no Windows code signing (no secrets in the
  workflow). macOS: right-click, Open. Windows: SmartScreen, "Run anyway".
- The Windows build has no HID transport yet (F-005), so it cannot reach an amp.
- Only the emulated amp is tested; nothing is verified on real hardware.
- Installer file names carry the `tauri.conf.json` version (0.1.0), not the tag suffix
  (`-alpha.1`); the release name and tag carry the suffix.
- Linux needs libusb and a udev rule for USB access.
- No auto-update, no Linux/macOS arm/x86 cross builds beyond what the runners produce.

## Out of scope

Signing, notarisation, auto-update, the Windows HID transport, hardware verification.
