# Feature 006: Release hardening for alpha 2

Status: Merged (PR #20, master 53a2d99). Released as `app-v0.1.1-alpha.1` (5 installers + SHA256SUMS.txt). Lessons: a hosted macOS runner can stay unavailable for hours (4 failed CI attempts, no steps run); master has no required checks, so the macOS Python result was awaited on the post-merge run before tagging.

## Problem

The 0.1.0 alpha release workflow (feature 005) works but: GitHub warns that the Node 20 based
actions are deprecated; CI tests two old Python versions while the engine is frozen with a third
setup; Linux jobs run on `ubuntu-22.04`, whose runner image is being retired; Windows users get an
msi and an NSIS installer although they want one portable exe; release file names do not say
which platform they are for in a uniform way; every PR commit runs CI twice (push + pull_request).
Alpha 2 (`app-v0.1.1-alpha.1`) fixes all of this. Owner decisions D1-D7 and the evidence are in
[research.md](./research.md).

## Requirements

- **FR-001 One Python version (D1).** Python **3.15** everywhere: `.python-version` = `3.15`,
  pyproject `requires-python = ">=3.15"`, mypy `python_version = "3.15"`, every workflow installs
  Python with `uv python install` (no version argument, so it reads `.python-version`; no other
  literal Python version in any workflow), `ci.yml` has no Python matrix (OS matrix
  `ubuntu-26.04` + `macos-latest`), docs (CLAUDE.md toolchain + Autoflow CI column, README
  Development, app/README prerequisites, constitution toolchain line as a PATCH amendment).
  Exception, documented in pyproject: ruff `target-version = "py313"` because the VM guest runs
  the source with Debian 13's Python 3.13 (research R1). The bump rule is written in README
  "Development". `scripts/uhid_shim.py` sets `_layout_ = "ms"` on its packed ctypes structures
  (removes the 3.15 deprecation warning, same layout).
- **FR-002 Runners (D2).** Every Linux job (ci, app-build, app-release build and publish,
  release.yml) runs on `ubuntu-26.04`; macOS `macos-latest`, Windows `windows-latest` unchanged.
  The Linux package list stays (all names exist on 26.04).
- **FR-003 Node (D3).** Node 26 in app-build and app-release (unchanged), `"engines":
  {"node": ">=26"}` in `app/tauri/package.json` (+ lockfile refreshed), docs say Node 26.
- **FR-004 Actions (D4).** In all four workflows: `actions/checkout@v7`, `actions/setup-node@v7`,
  `actions/upload-artifact@v7`, `actions/download-artifact@v8`, `astral-sh/setup-uv@v10.4.2`
  (full version: setup-uv publishes no major tags since v8), `softprops/action-gh-release@v3`,
  `dtolnay/rust-toolchain@stable`. No `@v4`/`@v2` left; no Node 20 action.
- **FR-005 Version 0.1.1 (D5).** `tauri.conf.json`, `app/tauri/package.json`,
  `app/tauri/package-lock.json` (both root entries), `app/Cargo.toml` workspace version and
  `app/Cargo.lock` (both workspace crates) say `0.1.1`. A new offline test
  (`tests/test_app_version.py`) fails if any of them disagree.
- **FR-006 Windows portable exe (D6).** The Windows build is `tauri build --no-bundle --features
  embedded-engine`: no msi, no NSIS. The frozen one-dir engine is packed into a deterministic zip
  (`app/ci/pack_engine.py`), embedded in the exe (`build.rs` + `include_bytes!`, cache key
  `<version>-<sha256[:16]>`) and on first start extracted once to
  `%LOCALAPPDATA%\OctaPro\engine\<key>\` (override `OCTAPRO_ENGINE_CACHE`, fallback the temp
  dir), atomically (partial dir + `.complete` marker + rename, safe for two instances, zip paths
  validated). Later starts reuse it; directories of other keys are removed best-effort after a
  successful start. Engine resolution with the feature: `OCTAPRO_ENGINE` > embedded. Without the
  feature (Linux, macOS, dev) behaviour is unchanged. Extraction errors become the existing fatal
  engine event with the directory and the error.
- **FR-007 No console windows (D6).** Release builds use the Windows GUI subsystem
  (`windows_subsystem = "windows"` when not a debug build) and the engine is spawned with
  `CREATE_NO_WINDOW` on Windows. Linux/macOS spawning is unchanged.
- **FR-008 Engine self-test (D6).** `octapro-tauri[.exe] --engine-selftest` runs before the Tauri
  builder (no window, no WebView): resolve the engine (FR-006 order; without the feature the
  current order with the exe directory in place of the resource dir), spawn it with the `fake`
  transport, `engine.hello` (api_version 1, non-empty engine version), `device.connect` on `fake`,
  shutdown, each RPC with a 30 s timeout. Exit 0 on success, 1 on any failure. A JSON report (`ok`, `error`, `engine_source`,
  `engine_path`, `extracted`, `extract_ms`, `hello_ms`, `api_version`, `engine_version`) goes to
  stderr and to the file named by `OCTAPRO_SELFTEST_REPORT` when set.
- **FR-009 CI smoke (D6).** On `windows-latest` (app-build and app-release) the exe is copied alone
  into an empty directory and the self-test runs twice with a fresh `OCTAPRO_ENGINE_CACHE`
  (`Start-Process -Wait -PassThru`, timeout 120 s): run 1 must report `engine_source=embedded`,
  `extracted=true`; run 2 `extracted=false`; both exit 0. Linux and macOS run the self-test once
  with `OCTAPRO_ENGINE` set to the frozen engine. No UI automation.
- **FR-010 Release names (D7).** `app/ci/collect_release.py` (stdlib only) copies the build
  outputs to `release-files/` as `OctaPro_<version>_<os>-<arch>.<ext>` (`linux-x64` AppImage, deb,
  rpm; `macos-arm64` dmg; `windows-x64` exe), version from `tauri.conf.json`, os/arch from
  arguments fed by `runner.os`/`runner.arch` (never parsed from Tauri's names). It fails when an
  expected kind for the OS is missing, two files map to one name, an unexpected installer kind
  is present (msi, NSIS exe), or `--tag` (`app-vX.Y.Z[-suffix]`) does not match the version.
  Unit tests in `tests/test_collect_release.py`; the workflow calls the script (no inline rename
  loop). `SHA256SUMS.txt` stays in the publish job.
- **FR-011 Workflow scope and dedupe (D7).** `ci.yml`: `push` only on `master`, `pull_request`,
  `workflow_dispatch`; Python matrix removed; the unused hidapi install steps removed.
  `app-build.yml`: `push` only on `master` (paths filter kept), `pull_request` (paths filter
  kept), `workflow_dispatch`; builds exactly what the release builds (FR-006, FR-009, FR-010
  without `--tag`) and uploads `release-files/` as `app-${{ matrix.os }}`; still no test suites.
  `app-release.yml`: same build plus `--tag` check; publish unchanged except action versions and
  runner. `release.yml` (CLI wheel): actions, runner and `uv python install` only.
- **FR-012 Docs and release notes.** `app/README.md` "Releases" and "CI" rewritten: artefact list
  with the new names, Windows portable exe (cache location, how to remove it, WebView2
  requirement with link, SmartScreen, AV false-positive advice), Linux glibc/distribution limit,
  trigger dedupe, self-test. The release `body` in `app-release.yml` lists the same limits.
  `CLAUDE.md` layout/Autoflow lines and the constitution toolchain line updated.
- **FR-013 Tests.** `tests/test_app_release_workflow.py` and `tests/test_app_build_workflow.py`
  updated (runner labels, action versions, no msi/nsis kinds, `--no-bundle`, collector call,
  self-test step, triggers); new `tests/test_workflows_common.py` checks all four workflows (no
  Node 20 actions, setup-uv pinned to a full version, no literal Python version, `ubuntu-26.04`
  only for Linux). Rust unit tests for the unpack module (key/dir layout, reuse, re-extract on
  missing exe, path traversal rejected, partial cleanup, race loser) and for engine resolution
  order; pytest for `pack_engine.py` (deterministic bytes, entries relative to the engine dir).

## Non-goals and known limits

- Signing, notarisation, auto-update, the Windows HID transport (F-005: the Windows app still
  cannot reach an amp), Intel macOS / Linux arm64 / Windows arm64 builds.
- Linux builds are made on Ubuntu 26.04 (glibc 2.43, webkit2gtk 2.52) and target 2026-era
  distributions; Ubuntu 24.04 / Debian 13 and older may not run them (README + release notes).
- The portable exe needs the WebView2 runtime (preinstalled on Windows 11 and updated Windows 10)
  and cannot install it.
- Unsigned exe: SmartScreen warns; an AV product may flag the extracted engine.
- The `.app` bundle on macOS is not shipped (dmg only). No setup-node npm cache.
- No hardware verification; only the emulated amp is tested.

## Risks

| Risk | Mitigation |
|---|---|
| Python 3.15 is 2 months old; a Windows/macOS-only wheel or PyInstaller hook issue | all compiled deps have cp315 wheels for all OS (R1); the dry run builds all three OS before the tag; fall back to 3.14 by changing `.python-version` + `requires-python` only |
| `tauri build --no-bundle --features` behaves differently on Windows than expected (binary name, resource copy) | self-test runs on the copied exe in an empty dir; collector fails loudly if `octapro-tauri.exe` is missing |
| AV/SmartScreen flags the self-extracting exe | fixed documented location, no packing, SHA256SUMS, README advice |
| 26.04-built Linux packages do not run on older distros | documented limit; build from source |
| Self-test hangs (GUI subsystem exe, pipes) | `Start-Process -Wait` with a 120 s timeout; the self-test has its own 30 s RPC timeout |
| Dedupe removes CI on pushed branches without a PR | `workflow_dispatch` on both workflows |

## Acceptance

1. Gates clean locally with Python 3.15: ruff, mypy, pytest; app gate (`app/vm/check.sh`).
2. `grep -rE '@v4|@v2|ubuntu-22.04|ubuntu-latest|3\.1[12]' .github/workflows` finds nothing.
3. Dry run (`workflow_dispatch` of app-release on the branch): three OS jobs green, no Node 20
   deprecation annotation, artefacts hold exactly `OctaPro_0.1.1_linux-x64.{AppImage,deb,rpm}`,
   `OctaPro_0.1.1_macos-arm64.dmg`, `OctaPro_0.1.1_windows-x64.exe`; Windows self-test log shows
   run 1 `extracted=true`, run 2 `extracted=false`, both exit 0; `extract_ms` recorded.
4. ci.yml and app-build run once per PR commit (not twice).
5. Linux VM end-to-end run (constitution) still green with the host build; screenshots in the PR.
6. After merge, tag `app-v0.1.1-alpha.1`: one pre-release with the five files above plus
   `SHA256SUMS.txt`, notes listing the known limits.
