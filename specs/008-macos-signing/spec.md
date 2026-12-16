# Feature 008: macOS first-run fix (signing, libusb, status text)

Status: Merged (PR #25, master 42d3d94). Released as `app-v0.2.1-alpha.1`. The CI macOS job signs
and verifies the bundle; a first start of a signed release on the owner's Mac has not been confirmed.

## Problem

Owner report (2026-12-15): `OctaPro_0.2.0_macos-arm64.dmg` (app-v0.2.0-alpha.1, unsigned build on a
GitHub arm64 runner, downloaded with Chrome) shows "OctaPro is damaged and can't be opened".
After `xattr` clearing the app starts but shows the red Disconnect label and, clipped, the raw
text `DEVICE_NOT_FOU...`. Evidence and hypotheses: [research.md](./research.md).

## Requirements

- **FR-001 Sealed ad-hoc signature.** The macOS build signs every nested Mach-O (deepest first)
  and then the bundle with identity `-` (`app/ci/sign_macos.py`), before the dmg is built with
  `hdiutil` from the signed app. Tauri only builds `--bundles app` on macOS. No certificate, no
  secret. The release still ships one macOS file `OctaPro_<version>_macos-arm64.dmg`.
- **FR-002 CI proof on the runner (app-build.yml and app-release.yml, identical).** Mount the
  dmg, copy the app out, set a quarantine attribute, `codesign --verify --deep --strict`,
  `codesign -dvv` (must show adhoc, sealed resources, bound Info.plist), run the engine self-test
  from the copy; `spctl --assess` is printed for information and never fails the job.
- **FR-003 Honest first-run text** in `app/README.md` and the release notes: "Open Anyway" in
  Privacy & Security, or `xattr -dr com.apple.quarantine`. Hardened runtime and notarisation are
  out of scope (no certificate).
- **FR-004 Status text.** Engine error codes map to short texts that fit the 96 px status box
  (`No amp found`, `No reply`, `Link lost`, `No USB library`, `Connection error` for unknown
  UPPER_CASE codes, other text truncated with an ellipsis). The full detail goes to the link log
  (Connection dialog > Copy log); the dialog has a sentence for the missing library.
- **FR-005 libusb.** `libusb-package` is a dependency; `HidTransport` uses its backend, falling
  back to pyusb's system search. No libusb at all raises `UsbLibraryMissing` -> engine error
  `USB_LIBRARY_MISSING` (-32014); `engine.hello.usb` reports the backend. The PyInstaller spec
  collects the library on macOS and Windows; Linux packages keep the system libusb. CI checks
  `hello.usb.available` on the frozen engine on macOS and Windows (no device needed).
- **FR-006 Version 0.2.1** in every declaration (`tests/test_app_version.py`).

## Non-goals and limits

Notarisation, Developer ID, hardened runtime, a Windows HID transport (libusb on Windows needs a
WinUSB driver bound to the amp), universal2 macOS builds (arm64 only, as before).

## Unproven until CI / a Mac

- That Gatekeeper accepts the new bundle after "Open Anyway" (static analysis explains the old
  failure, it cannot prove the new bundle passes).
- That `codesign` accepts signing the PyInstaller layout (CI verifies and fails the job if not).
- The PyInstaller collection of the libusb dylib on macOS/Windows (CI hello check).
