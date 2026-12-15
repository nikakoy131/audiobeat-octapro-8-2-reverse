# Research: macOS first-run failure (feature 008)

Method: the released `OctaPro_0.2.0_macos-arm64.dmg` (app-v0.2.0-alpha.1) was downloaded to a
scratch directory (never executed), the UDIF container was decompressed and the HFS+ volume
extracted with small stdlib Python readers, and every file was parsed statically (Mach-O load
commands, code-signature blob).

## R1 What the released bundle contains

- `OctaPro.app/Contents/{Info.plist, MacOS/octapro-tauri, Resources/icon.icns,
  Resources/engine/}`; **no `Contents/_CodeSignature`**, i.e. no sealed resources.
- 62 Mach-O files: the main binary and 61 engine files (`octapro-engine`, `libpython3.15.dylib`,
  `libusb-1.0.dylib`, 58 `.so`).
- The main binary carries only a **linker-signed ad-hoc** code directory (flags `0x20002`,
  no special slots: Info.plist and resources are not bound). The 61 engine files carry the ad-hoc
  signatures PyInstaller adds (flags `0x2`).
- Info.plist is fine (Bluetooth usage key present), the layout is conventional: hypothesis (d) is
  refuted, and the code is not misplaced (c): nothing non-code is in `MacOS/`.

## R2 Cause (most likely)

A quarantined bundle whose main executable has a signature but whose bundle has no resource seal
and an unbound Info.plist, with 61 unsealed nested binaries, fails Gatekeeper's integrity check;
macOS then says "damaged" rather than "unidentified developer" (hypotheses (a)/(b) combined:
Tauri signed nothing at bundle level; the signatures present do not form a valid sealed bundle).
Static analysis cannot reproduce Gatekeeper, so this is the best-supported explanation, not a
proof. The fix is made robust to all of (a)-(c): sign each nested Mach-O, then seal the bundle,
then check with `codesign --verify --deep --strict` on the mounted dmg in CI.

## R3 Design

Ad hoc only (no account): `app/ci/sign_macos.py` signs deepest-first, then the bundle with
`--identifier dev.octapro.desktop`, verifies, and builds the dmg with `ditto` + `hdiutil`
(UDZO) because Tauri would create its dmg before our signing. Tauri runs with `--bundles app` on
macOS. The collector still finds `bundle/dmg/*.dmg`. Hardened runtime needs a real identity to be
meaningful, so it is not used. Modern macOS no longer offers "right-click > Open" for such apps;
the working paths are "Open Anyway" and `xattr -dr com.apple.quarantine`.

## R4 libusb (premise corrected)

The released macOS engine **did** contain `_internal/libusb-1.0.dylib` (arm64, from the runner's
Homebrew via PyInstaller's pyusb hook; its install name is `@rpath/libusb-1.0.0.dylib`).
The owner's `DEVICE_NOT_FOUND` rather than a no-backend error shows the backend loaded and simply
found no amp attached. Bundling still depended on the runner image having Homebrew libusb, so
the engine now uses `libusb-package` 1.0.30.1 (wheels: macOS arm64 and x86_64, Windows win_amd64
and win32, manylinux/musllinux; wrapper licence Apache-2.0, bundled libusb LGPL-2.1, dynamically
loaded; the arm64 dylib is linker-signed ad hoc and is re-signed by our script). Windows had no
libusb bundled at all before. Linux packages keep the system libusb.

## R5 UI

`connection.ts` showed the engine's error name verbatim; the status box is 96 px wide (about 16
characters at 11 px) and right-aligned, so `DEVICE_NOT_FOUND` was clipped. Mapping by code, with
a generic fallback and truncation, is in `statusText`.
