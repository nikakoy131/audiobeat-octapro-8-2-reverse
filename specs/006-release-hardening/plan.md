# Implementation Plan: Release hardening for alpha 2

**Branch**: `006-release-hardening` | **Date**: 2026-12-14 | **Spec**: [spec.md](./spec.md)

## Summary

Toolchain and CI refresh (Python 3.15 only, `ubuntu-26.04`, Node 26, current action majors,
trigger dedupe), app version 0.1.1, a Windows portable single exe with the frozen engine embedded
and extracted once to a per-user cache (proved on the Windows runner by a hidden
`--engine-selftest`), and platform-tagged release names produced by a tested collector script.
No protocol, engine API or UI change. Evidence and decisions: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.15 (scripts, tests, engine freeze); Rust stable (Tauri shell,
engine-client); TypeScript (unchanged); GitHub Actions YAML; PowerShell/bash in workflow steps.

**Primary Dependencies**: new Rust crates: `zip` 9.x (`default-features = false, features =
["deflate"]`) in `engine-client`; `sha2` 0.11 as an optional build-dependency of `octapro-tauri`
(only with feature `embedded-engine`). No new Python or npm dependency.

**Testing**: pytest (workflow text tests, collector, packer, version consistency); `cargo test
--workspace` (unpack module, engine resolution, self-test report shape); CI self-test on all three
OS; dry run via `workflow_dispatch`. Linux only locally.

**Constraints**: public repo; no secrets in workflows; Linux/macOS bundle layout unchanged; the
VM guest still imports the source with Python 3.13 (ruff target py313).

## Constitution Check

- I Public repo: no binaries committed; zips are built in CI only. PASS.
- II Wording: PASS.
- III Quality gate: toolchain line changes from Python 3.11 to 3.15 -> constitution PATCH
  amendment (1.1.1 -> 1.1.2) in this feature, CLAUDE.md updated in the same commit. New
  behaviour (collector, packer, unpack, self-test, resolution) comes with tests. PASS.
- IV-VI: no protocol or device behaviour touched. PASS.
- VII Delivery: tags pushed only by the root agent for the release task; dry run first. PASS.

## Design

### Workflows

```text
ci.yml          on: push [master], pull_request, workflow_dispatch
                matrix os [ubuntu-26.04, macos-latest]; setup-uv v10.4.2; uv python install;
                uv sync; ruff; mypy; pytest
app-build.yml   on: push [master] + paths, pull_request + paths, workflow_dispatch
                matrix os [ubuntu-26.04, macos-latest, windows-latest]
                -> shared step sequence (below) without --tag
app-release.yml on: tags app-v*, workflow_dispatch
                same step sequence with --tag on tag runs; publish (ubuntu-26.04,
                download-artifact v8 pattern installers-* merge-multiple, SHA256SUMS,
                action-gh-release v3)
release.yml     ubuntu-26.04, checkout v7, setup-uv v10.4.2, uv python install, uv build,
                action-gh-release v3
```

Shared build sequence (kept textually identical in app-build and app-release; a test compares
the two step lists by name):

1. checkout (fetch-depth 0), setup-uv, `uv python install`, Linux apt packages.
2. (release, tag runs) `SETUPTOOLS_SCM_PRETEND_VERSION` from the tag.
3. `uv sync --group freeze`; PyInstaller one-dir as today.
4. Windows only: `uv run python app/ci/pack_engine.py app/engine/dist/octapro-engine
   app/engine/dist/octapro-engine.zip`; export `OCTAPRO_ENGINE_ZIP` (absolute path).
5. setup-node 26, rust stable, `npm ci`; Linux/macOS: `npm run tauri build`; Windows:
   `npm run tauri build -- --no-bundle --features embedded-engine`.
6. Self-test (FR-009): Windows PowerShell step (copy exe to `$env:RUNNER_TEMP\portable`, fresh
   cache dir, two runs, check exit codes and report JSON with `ConvertFrom-Json`); Linux/macOS
   bash step with `OCTAPRO_ENGINE`.
7. `uv run python app/ci/collect_release.py --build-dir app/target/release --os <linux|macos|windows>
   --arch <x64|arm64> --out release-files [--tag $GITHUB_REF_NAME]`; os/arch mapped from
   `runner.os`/`runner.arch` in the step.
8. upload-artifact v7: `installers-${{ matrix.os }}` (release) / `app-${{ matrix.os }}` (build).
   app-build keeps its `engine-${{ matrix.os }}` upload.

### `app/ci/collect_release.py`

Pure functions (imported by the test via `importlib` from the file path):
`release_name(kind, version, os, arch) -> str`, `KINDS` table (`appimage`, `deb`, `rpm`, `dmg`,
`exe`) with source glob relative to `--build-dir` (`bundle/appimage/*.AppImage`,
`bundle/deb/*.deb`, `bundle/rpm/*.rpm`, `bundle/dmg/*.dmg`, `octapro-tauri.exe`), `EXPECTED =
{"linux": {appimage, deb, rpm}, "macos": {dmg}, "windows": {exe}}`, `FORBIDDEN` globs
(`bundle/msi/*`, `bundle/nsis/*`), `tag_version(tag) -> str` (`app-v0.1.1-alpha.1` ->
`0.1.1`, error otherwise), `read_version(conf_path)`, `plan(build_dir, os, arch, version) ->
list[(src, dest_name)]` (raises on missing/duplicate/forbidden), `main(argv)` copies and prints
the list. Exit 2 on errors with one clear line.

### `app/ci/pack_engine.py`

`pack(src_dir, zip_path)`: walk sorted, entries relative to `src_dir` with `/` separators,
`ZipInfo` date fixed (1980-01-01), external attrs keep the exec bit, `ZIP_DEFLATED` level 9.
Same input -> identical bytes. Refuses an empty dir or a dir without `octapro-engine[.exe]`.

### Rust

- `app/crates/engine-client/src/unpack.rs` (new, all platforms):
  `pub fn cache_root(env: Option<OsString>, local_app_data: Option<OsString>, temp: &Path) ->
  Vec<PathBuf>` (candidate order), `pub fn ensure_unpacked(zip: &[u8], key: &str, roots:
  &[PathBuf], exe_name: &str) -> Result<Unpacked, UnpackError>` with `Unpacked { dir, exe,
  extracted: bool, millis: u128 }`, `pub fn cleanup_siblings(root: &Path, keep: &str)`. Uses
  `zip::ZipArchive::new(Cursor)` and `enclosed_name()`; sets the exec bit on Unix (tests).
- `process.rs`: on Windows add `CREATE_NO_WINDOW` via `std::os::windows::process::CommandExt`
  (cfg(windows) only).
- `app/tauri/src-tauri/Cargo.toml`: `[features] embedded-engine = ["dep:sha2"]` with `sha2` in
  `[build-dependencies]` as optional.
- `build.rs`: if `CARGO_FEATURE_EMBEDDED_ENGINE` is set, require `OCTAPRO_ENGINE_ZIP`, hash it,
  emit `cargo:rustc-env=OCTAPRO_ENGINE_ZIP_PATH=...`, `cargo:rustc-env=OCTAPRO_ENGINE_KEY=...`,
  `cargo:rerun-if-env-changed=OCTAPRO_ENGINE_ZIP`, `cargo:rerun-if-changed=<zip>`; then
  `tauri_build::build()`.
- `src/engine_path.rs` (new): `enum Source { Env, Embedded, Resource, Default }`,
  `fn resolve(env: Option<OsString>, resource_dir: Option<PathBuf>, embedded: Option<&Embedded>)
  -> Result<(PathBuf, Source, Option<Unpacked>), String>` - pure, unit-tested;
  `#[cfg(feature = "embedded-engine")] static ENGINE_ZIP: &[u8] =
  include_bytes!(env!("OCTAPRO_ENGINE_ZIP_PATH"));`.
- `src/selftest.rs` (new): `fn run() -> i32` and `fn report_json(...) -> Value` (shape tested).
- `main.rs`: `#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]`; at the top of
  `main()` handle `--engine-selftest`; `engine_program` uses `engine_path::resolve`; after the
  engine started successfully, `cleanup_siblings` (embedded builds only).

### Version and docs

Version bump as FR-005 (lockfiles via `cargo update -w` / `npm install --package-lock-only`).
Docs per FR-012; constitution 1.1.2.

## Project Structure (touched)

```text
.python-version, pyproject.toml, CLAUDE.md, README.md, .specify/memory/constitution.md
.github/workflows/{ci,app-build,app-release,release}.yml
app/ci/{collect_release.py,pack_engine.py}            (new)
app/Cargo.toml, app/Cargo.lock
app/crates/engine-client/{Cargo.toml,src/lib.rs,src/unpack.rs,src/process.rs}
app/tauri/src-tauri/{Cargo.toml,build.rs,tauri.conf.json,src/main.rs,src/engine_path.rs,src/selftest.rs}
app/tauri/{package.json,package-lock.json}, app/README.md
scripts/uhid_shim.py
tests/{test_app_release_workflow.py,test_app_build_workflow.py,test_workflows_common.py,
       test_collect_release.py,test_pack_engine.py,test_app_version.py}
       (first two changed, the other four new)
```

## Verification

Local (Linux): Python gate on 3.15, `app/vm/check.sh`, `actionlint` (pinned, as in 005), a local
`--engine-selftest` of the Linux build with `OCTAPRO_ENGINE`, and an `embedded-engine` build on
Linux (`OCTAPRO_ENGINE_ZIP` from a Linux freeze) whose self-test must report
`engine_source=embedded` - the feature is platform-neutral, so the Windows path is exercised on
Linux before CI. Then the VM end-to-end run (host build) and the `workflow_dispatch` dry run.
