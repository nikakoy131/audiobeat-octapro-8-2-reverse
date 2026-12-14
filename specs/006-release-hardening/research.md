# Research: release hardening for alpha 2 (feature 006)

Evidence gathered 2026-12-14 with `gh api` (REST), PyPI/crates.io JSON, packages.ubuntu.com and
local runs in this worktree. Owner decisions D1-D7 (final, 2026-12-14, full-auto) are copied
first; each section then records what was checked and what was decided.

## Owner decisions (copied)

- **D1** ONE Python version everywhere (ci.yml, app-build, app-release, release.yml,
  `.python-version`, pyproject `requires-python`, docs). Python has no LTS: pick the newest
  stable CPython that every dependency and PyInstaller support; verify locally (pytest, ruff,
  mypy, PyInstaller freeze); fall back one minor and say why if something fails. Rule: bump when
  the next release has a stable ecosystem. ci.yml then has no Python matrix (OS matrix ubuntu +
  macOS only).
- **D2** `ubuntu-26.04` runners instead of `ubuntu-22.04` / `ubuntu-latest` in all workflows if
  the x64 label exists. Check the Tauri 2 Linux build packages on 26.04 and record the glibc
  trade-off as a known limit (README + release notes).
- **D3** Node 26 everywhere (workflows, docs, `engines` in `app/tauri/package.json`).
- **D4** Bump every action in all four workflows to its current major (removes the "Node.js 20 is
  deprecated" warning); verify the inputs we rely on from the release notes.
- **D5** App version 0.1.0 -> 0.1.1 everywhere it is declared; tag `app-v0.1.1-alpha.1` (root
  agent tags).
- **D6** Windows ships ONE artefact: a portable single exe (no msi, no NSIS). Embed the frozen
  engine, extract once to a per-user cache keyed by hash, keep Linux/macOS untouched; CI smoke
  test on the Windows runner (hidden self-test, no UI automation). Fallback (zip with exe +
  `engine/`) only if single-exe proves infeasible.
- **D7** Release names `OctaPro_<version>_<os>-<arch>.<ext>`; `SHA256SUMS.txt` stays; the rename
  logic is a small tested script, not inline YAML. Decide app-build.yml scope and push-trigger
  dedupe.

## R1 Python version (D1) -> **3.15**

Evidence:

- CPython tags (`gh api repos/python/cpython/tags`): `v3.15.0` tagged 2026-10-09, latest
  `v3.15.3` tagged 2026-12-08; `v3.16.0a2` is the newest pre-release. 3.15 is therefore the
  newest **stable** minor (the brief's "3.15 is beta" was out of date; the local uv 0.11.31
  still lists only `3.15.0b4`, uv 0.13.15 lists 3.15.3).
- GitHub runner image Ubuntu 26.04 (image 20261129.15.1) has 3.15.2 in its tool cache; uv
  downloads python-build-standalone builds anyway.
- PyPI: PyInstaller 6.22.3 (`requires_python <3.16,>=3.8`, classifier 3.15);
  pyinstaller-hooks-contrib 2026.11 (py3); mypy 2.4.1 has cp315 wheels for manylinux, macOS and
  win_amd64; every other compiled package in the resolution has cp315 wheels for all three OS:
  pydantic-core 2.50.5, librt 0.17.0, ast-serialize 0.13.1; optional `ble` extras: dbus-fast
  5.2.0 (Linux/macOS), pyobjc-core 13.1 (macOS), winrt-runtime 4.2.1 (Windows). Pure-Python:
  typer, rich, pyusb, pefile, scapy, capstone (py3 wheel).
- Local run with CPython 3.15.3 (separate venv, worktree untouched):
  `ruff check src tests` clean, `mypy src` clean (44 files), `pytest` **755 passed, 1 skipped**;
  PyInstaller one-dir freeze of `app/engine/octapro-engine.spec` succeeded in 46 s (27 MB) and
  `app/engine/smoke_client.py --transport fake` passed every step (hello 140 ms).
- Re-lock with `requires-python = ">=3.15"` (uv 0.13.15, scratch copy): 49 packages resolve.
  `uv.lock` is git-ignored in this repo, so nothing to commit there.
- Warnings seen on 3.15: `scripts/uhid_shim.py` ctypes structures with `_pack_` and no
  `_layout_` raise `DeprecationWarning` (error from 3.19). Setting `_layout_ = "ms"` keeps the
  identical layout (all fields are packed to 1 byte) and is ignored by older Pythons.
- `ruff --target-version py315` reports 7 x UP037 (quoted annotations, fixable because 3.14+
  defers annotation evaluation).

Decision: **Python 3.15** for CI, the frozen engine, `.python-version` (`3.15`, uv takes the
newest patch), `requires-python = ">=3.15"`, mypy `python_version = "3.15"`, docs and the
constitution toolchain line. No fallback to 3.14 was needed.

One deliberate exception: ruff `target-version` stays **py313**, with a comment. Reason: the VM
harness runs the CLI source and the uhid shim (which imports `octapro.transport.amp_state`) with
the guest's system Python (Debian 13 = 3.13) via `PYTHONPATH` (`app/vm/guest-site.sh`,
`octaproctl-guest.sh`, `guest-run.sh`, `shim.sh`). Letting UP037 unquote annotations would make
those modules fail to import on 3.13 (forward references are evaluated eagerly there). The
py313 target also makes ruff flag 3.14+-only syntax. This is a source-syntax floor for the VM
guest, not a supported runtime; `requires-python` still says 3.15.

Bump rule (recorded in README "Development" and here): move to the next CPython minor once it has
had its first bug-fix release **and** PyInstaller, mypy and every compiled dependency publish
wheels for it on Linux, macOS and Windows; change `.python-version` and `requires-python` in one
commit and nothing else needs editing (workflows read `.python-version`).

Local tooling note: uv older than ~0.12 does not know 3.15 final; run `uv self update` (or
`uvx uv@latest python install 3.15`) once on the host.

## R2 Runner labels (D2) -> **ubuntu-26.04**

Evidence (`gh api repos/actions/runner-images/contents/README.md`): the table lists
"Ubuntu 26.04 | x64 | `ubuntu-latest` or `ubuntu-26.04`" and "Ubuntu 26.04 Arm64 |
`ubuntu-26.04-arm`". `images/ubuntu/Ubuntu2604-Readme.md`: OS 26.04.1 LTS, image 20261129.15.1;
announcements: "`ubuntu-latest` label will use Ubuntu 26.04 in November 2026" and "Ubuntu 22 based
runner images will begin deprecation on September 17th and will be fully unsupported by April
17th" (so `ubuntu-22.04` has to go anyway).

Tauri 2 build packages on 26.04 "resolute" (packages.ubuntu.com, HTTP 200): libwebkit2gtk-4.1-dev
2.52.6, libgtk-3-dev 3.24.52, librsvg2-dev 2.61.3, libxdo-dev, libssl-dev 3.5.5,
libayatana-appindicator3-dev 0.5.94, libusb-1.0-0 1.0.29, patchelf 0.18.0. The existing apt line
works unchanged.

glibc trade-off: 26.04 ships libc6 **2.43** (22.04: 2.35, 24.04: 2.39, Debian 13: 2.41). Binaries
linked on 26.04 may need symbols up to GLIBC_2.43, and the .deb/.rpm declare dependencies on the
26.04 library versions (webkit2gtk 2.52 etc.). The AppImage bundles most libraries but not glibc.
Known limit (README + release notes): **the Linux builds target 2026-era distributions (Ubuntu
26.04, Fedora 44 or newer); older distributions such as Ubuntu 24.04 or Debian 13 may refuse to
run them - build from source there.** The owner's local VM is not affected (it runs host builds).

macOS: `macos-latest` = macOS 26 arm64 (unchanged, arm64 only). Windows: `windows-latest` =
Windows Server 2025 (unchanged).

Decision: every Linux `runs-on` (ci, app-build, app-release build + publish, release.yml) becomes
`ubuntu-26.04` (pinned, not `ubuntu-latest`, so the image does not move under us).

## R3 Node (D3) -> **26**

Node 26 has been LTS since October 2026 (constitution says "Node LTS"); the runner tool cache has
26.13.1. Only app-build/app-release install Node (already `node-version: 26`); ci.yml and
release.yml use no Node. Decision: keep `26`, add `"engines": { "node": ">=26" }` to
`app/tauri/package.json` (npm only warns; documents the floor), refresh `package-lock.json`, and
replace "node 22+" in the docs.

## R4 Action majors (D4)

Latest releases (`gh api repos/<action>/releases`) and floating tags (`git/ref/tags/<major>`):

| Action | Was | Now | Floating major tag | Changes that matter to us |
|---|---|---|---|---|
| actions/checkout | v4 | **v7** (7.0.1) | `v7` exists | v5/v6: node24; v7: dependency bumps. `fetch-depth: 0` unchanged. |
| actions/setup-node | v4 | **v7** (7.2.0) | `v7` exists | v5: auto npm cache only when the root package.json has `packageManager` (ours has none, so no cache; we keep it that way); v6: auto cache limited to npm; v7: ESM, removed the dummy `NODE_AUTH_TOKEN`. `node-version` unchanged. |
| actions/upload-artifact | v4 | **v7** (7.0.2) | `v7` exists | v6: node24; v7: new `archive` input (default true, still zips). `name`/`path` unchanged; names must stay unique per run (already `-${{ matrix.os }}`). |
| actions/download-artifact | v4 | **v8** (8.0.2) | `v8` exists | v5: path change only for downloads **by ID** (we use `pattern`); v8: digest mismatch now errors (good), non-zip (direct) uploads are not unzipped. `pattern` + `merge-multiple` unchanged. |
| astral-sh/setup-uv | v4 | **v10.4.2** | **no** `v10` tag | Since v8 releases are immutable and major/minor tags are no longer published, so it MUST be pinned to the full version. v5: cache on by default; v6: no implicit venv activation (we use `uv run`); v7: node24; v9: `prune-cache` default false; v10: cache off for `pull_request_target`/`workflow_run`/`release` events (none used). |
| softprops/action-gh-release | v2 | **v3** (3.0.6) | `v3` exists | v3: node24 only. Inputs `files`, `prerelease`, `body`, `generate_release_notes` unchanged (`body` is prepended to generated notes). |
| dtolnay/rust-toolchain | stable | stable (branch) | n/a | composite action, no Node runtime. |

Decision: use `@v7`, `@v7`, `@v7`, `@v8`, `@v3`, `astral-sh/setup-uv@v10.4.2`, `@stable`. A
text test asserts no `@v4`/`@v2` reference remains and that setup-uv is pinned to a full version.

## R5 Version 0.1.1 (D5)

Declarations of the app version: `app/tauri/src-tauri/tauri.conf.json` `version`,
`app/tauri/package.json` `version`, `app/tauri/package-lock.json` (root `version` and
`packages[""].version`), `app/Cargo.toml` `[workspace.package] version` (inherited by
`engine-client` and `octapro-tauri`), `app/Cargo.lock` (both workspace crates). The UI shows
`env!("CARGO_PKG_VERSION")` via `app_config` in the Versions dialog; tests use literal
placeholder strings (`store.test.ts` "0.1.0", `versions.test.ts` "0.3.0") that do not read the
declared version - they stay as they are. The engine version comes from the tag
(`SETUPTOOLS_SCM_PRETEND_VERSION`). A new offline test asserts that all declarations agree, so a
future bump cannot miss one.

## R6 Windows portable single exe (D6) -> **embedded zip, extract once**

Today: `bundle.resources` copies the PyInstaller one-dir engine to `<resource_dir>/engine/`; on
Windows the resource dir is the exe's directory, so a bare `octapro-tauri.exe` cannot find the
engine. `tauri build` on Windows produces msi + NSIS (`targets: "all"`).

Options measured (Linux, CPython 3.15.3, same spec file):

| Option | Size | Start of `engine.hello` | Notes |
|---|---|---|---|
| A. one-dir engine zipped into the exe, extracted once to a per-user cache | one-dir 27 MB raw, ~12 MB deflate | 140 ms after first run (same as today); first run adds one extraction | no per-launch temp files |
| B. PyInstaller onefile embedded, written once to the cache | 14 MB | 340 ms on **every** start | onefile self-extracts to `%TEMP%\_MEIxxxx` each launch; leftovers after crashes; per-launch extraction is the pattern AV heuristics dislike most |
| C. zip with exe + `engine/` (fallback) | ~same | 140 ms | two files, not a single exe |

Decision: **option A.** It is feasible with stable Tauri 2.13 features, so the fallback C is not
used.

Design:

1. Build: freeze the one-dir engine as today; `app/ci/pack_engine.py` packs it into a
   deterministic zip (sorted entries, fixed timestamps, deflate) so the same engine gives the same
   hash. `tauri build --no-bundle --features embedded-engine` with `OCTAPRO_ENGINE_ZIP=<zip>`:
   `build.rs` (only when the feature is on) checks the file, computes its SHA-256 (`sha2`
   build-dependency) and exports `OCTAPRO_ENGINE_ZIP_PATH` and `OCTAPRO_ENGINE_KEY`
   (`<CARGO_PKG_VERSION>-<first 16 hex of sha256>`) for `include_bytes!`. `--no-bundle` stops msi
   and NSIS; the artefact is `app/target/release/octapro-tauri.exe` (Tauri keeps the Cargo
   binary name; confirmed on the Linux build tree: `app/target/release/octapro-tauri`).
2. Runtime (feature on): engine resolution order is `OCTAPRO_ENGINE` > embedded engine. The
   resource-dir lookup is skipped in this build, so a stray `engine/` folder (e.g. the one
   tauri-build copies into `target/release/`) cannot mask a broken embedded path. Without the
   feature (Linux, macOS, dev) the order is unchanged.
3. Extraction (`engine-client` module `unpack`, platform-neutral, unit-tested on Linux): cache
   root `OCTAPRO_ENGINE_CACHE`, else `%LOCALAPPDATA%\OctaPro\engine`, else
   `<temp>\OctaPro\engine`. If `<root>\<key>\.complete` and the engine exe exist, use them (no
   extraction). Otherwise extract into `<root>\<key>.partial-<pid>` (entries checked with
   `enclosed_name()`, no absolute or `..` paths), write `.complete`, then rename to `<root>\<key>`;
   if the rename loses a race with another instance that finished first, delete the partial dir
   and use the winner's. A half-written cache (no `.complete`) is removed and redone.
4. Cleanup: after a successful start, best-effort removal of sibling directories that are not
   the current key (older versions, stale `.partial-*` older than one hour); errors (files in use
   by a still-running older instance) are ignored. Manual removal: delete
   `%LOCALAPPDATA%\OctaPro` (documented; a portable app has no uninstaller).
5. No console windows: release builds set `windows_subsystem = "windows"` (today a console window
   opens next to the app) and the engine is spawned with `CREATE_NO_WINDOW` on Windows (the
   PyInstaller engine is a console program, `console=True`; without the flag Windows opens a
   second console for it).
6. Self-test: `octapro-tauri.exe --engine-selftest` runs **before** the Tauri builder (no window,
   no WebView2 needed): resolve the engine as above, spawn it with `OCTAPRO_TRANSPORT=fake`,
   `engine.hello` (api_version 1, non-empty engine_version), `device.connect` on the `fake`
   transport, shutdown; exit 0 on success, 1 otherwise. It writes a JSON report to
   `OCTAPRO_SELFTEST_REPORT` (if set) and stderr: `engine_source` (`env`/`embedded`/`resource`/
   `default`), `engine_path`, `extracted` (bool), `extract_ms`, `hello_ms`, `api_version`,
   `engine_version`, `ok`, `error`. Because the GUI-subsystem exe detaches from the console, CI
   runs it with `Start-Process -Wait -PassThru` and reads the exit code and the report file.
7. CI smoke (Windows, app-build and app-release): copy the exe alone into an empty directory,
   set a fresh `OCTAPRO_ENGINE_CACHE`, run the self-test twice: run 1 must report
   `engine_source=embedded, extracted=true`; run 2 `extracted=false`. Linux/macOS run the same
   self-test with `OCTAPRO_ENGINE` pointing at the frozen one-dir engine (proves the frozen engine
   starts on that OS; bundle layout unchanged).

Startup cost: first launch pays one extraction (~12 MB compressed, ~27 MB written on Linux; the
Windows one-dir is of the same order) plus Defender scanning the new files, expected well under a
few seconds; later launches only stat two files. The self-test report records `extract_ms` on the
Windows runner (recorded in the dry run, T014).

Antivirus / SmartScreen: the exe is unsigned, so SmartScreen shows "Windows protected your PC"
("More info", "Run anyway"), as for the 0.1.0 NSIS installer. An exe that drops and starts another
exe is a pattern some AV heuristics flag; mitigations: a fixed, documented location under
`%LOCALAPPDATA%\OctaPro`, no packing/obfuscation (UPX stays off), deterministic content, SHA-256 in
`SHA256SUMS.txt`, and the one-time extraction (option B would extract on every launch). Residual
risk: a false positive quarantines `octapro-engine.exe`; the app then shows the engine start
error (fatal engine event with the path) and README tells the user what to do.

WebView2: the portable exe cannot bootstrap the Microsoft Edge WebView2 Runtime (installers can).
It is preinstalled on Windows 11 and delivered to Windows 10 by Windows Update; where it is
missing the app cannot open its window. Documented requirement with the download link
(`https://developer.microsoft.com/microsoft-edge/webview2/`), no fix in this feature.

Failure modes and behaviour:

| Failure | Behaviour |
|---|---|
| cache root not writable | try the next root (LOCALAPPDATA -> temp); all fail -> fatal engine event "cannot unpack engine to <dir>: <error>" |
| disk full / extraction error | partial dir removed; fatal event with the error |
| cache tampered (engine exe deleted) | `.complete` present but exe missing -> re-extract |
| AV quarantine of the engine exe | spawn fails -> fatal event naming the path; README section |
| two instances start at once | atomic rename; loser uses the winner's directory |
| corrupt embedded zip (build bug) | self-test fails in CI before any release |

## R7 Release names and workflow scope (D7)

Tauri names today (`tauri build`, v2.13): `OctaPro_0.1.0_amd64.AppImage`,
`OctaPro_0.1.0_amd64.deb`, `OctaPro-0.1.0-1.x86_64.rpm`, `OctaPro_0.1.0_aarch64.dmg`; Windows (new)
`octapro-tauri.exe`. New names, `OctaPro_<version>_<os>-<arch>.<ext>` with `<version>` = the
`tauri.conf.json` version (owner example `OctaPro_0.1.1_linux-x64.AppImage`):

| Source (glob under the build tree) | os | Name |
|---|---|---|
| `bundle/appimage/*.AppImage` | linux | `OctaPro_0.1.1_linux-x64.AppImage` |
| `bundle/deb/*.deb` | linux | `OctaPro_0.1.1_linux-x64.deb` |
| `bundle/rpm/*.rpm` | linux | `OctaPro_0.1.1_linux-x64.rpm` |
| `bundle/dmg/*.dmg` | macos | `OctaPro_0.1.1_macos-arm64.dmg` |
| `octapro-tauri.exe` (no-bundle) | windows | `OctaPro_0.1.1_windows-x64.exe` |

Arch comes from the runner (`runner.arch`: `X64` -> `x64`, `ARM64` -> `arm64`), never parsed
from Tauri's names (that caused the doubled-arch bug in 005). The collector
(`app/ci/collect_release.py`, stdlib only, tested by `tests/test_collect_release.py`) fails when
an expected kind for the OS is missing, when two files map to the same name, when an unexpected
installer kind appears (e.g. an msi on Windows), or when `--tag app-vX.Y.Z[-suffix]` does not
match the `tauri.conf.json` version `X.Y.Z`. The `.app` directory on macOS is not shipped (dmg
only). `SHA256SUMS.txt` is unchanged (publish job).

Workflow scope:

- `app-build.yml` keeps its role (PR/master build check, no tests) but now builds what the release
  builds: Windows portable exe with the embedded engine + the self-test (a smoke check, not a test
  suite), and runs the collector without `--tag` so naming bugs surface before a tag. It also
  uploads the collected files as `app-${{ matrix.os }}`.
- Dedupe: today `ci.yml` (`on: push` + `pull_request`, no filters) and `app-build.yml` run twice
  for every PR commit. Decision: `push` only on `master` (plus the existing `paths` filter in
  app-build), `pull_request` unchanged, and `workflow_dispatch` added to both so a branch without
  a PR can still be checked by hand. Tags: `ci.yml` does not need tag runs (release workflows
  build from the tag themselves).
- Check names change (ci.yml job name drops the Python version); `master` has no branch
  protection or required status checks (`gh api .../branches/master`), so nothing to update.
- ci.yml: remove the `libhidapi-dev` / `brew install hidapi` steps - no dependency uses hidapi
  (`grep` finds no `import hid` outside a comment), and the apt step had no `apt-get update`.

## R8 Things checked and left alone

- `app/tauri/package.json` `name` (`octapro-app-prototype-a`) is internal; not renamed.
- `typer[all]` extra no longer exists (uv warns); harmless, out of scope.
- Intel macOS and Linux arm64 builds: not added (runners exist, scope creep).
- `src/octapro/_version.py` is tracked but rewritten by every build; implementers must not commit
  that churn.
