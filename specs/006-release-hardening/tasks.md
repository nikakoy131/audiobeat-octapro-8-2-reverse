# Tasks: Release hardening for alpha 2 (feature 006)

Rules: tests first in each task (write them, see them fail, then implement); one commit per task
(Conventional Commits, `git -c user.name=nikakoy -c user.email=nikakoy131@users.noreply.github.com
commit`, trailer); never push or tag (root agent only); do not commit the churn in
`src/octapro/_version.py`; one heavy job at a time. Python gate after every task:
`uv run ruff check src tests && uv run mypy src && uv run pytest`; app gate (`app/vm/check.sh`)
after every task touching `app/`. Progress:
`.specify/scripts/bash/progress.sh 006-release-hardening task-done "T0NN: ..."` from the main
checkout. Prerequisite on the host: uv new enough to know CPython 3.15 final (`uv self update`
or `uvx uv@latest python install 3.15`).

## Phase 1: toolchain

- [x] T001 (python) Python 3.15 only (FR-001). Tests first: `tests/test_workflows_common.py` with
      the Python checks only (no literal `3.1x` Python version and no `python-version` matrix in
      any `.github/workflows/*.yml`; every workflow that runs `uv` has a bare `uv python
      install`; `.python-version` == `3.15`; pyproject `requires-python == ">=3.15"`, mypy
      `python_version == "3.15"`, ruff `target-version == "py313"` with a comment naming the VM
      guest). Then edit `.python-version`, `pyproject.toml`, `.github/workflows/ci.yml` (drop the
      python matrix, `uv python install`, job name `${{ matrix.os }}`), `app-build.yml`,
      `app-release.yml`, `release.yml` (add `uv python install` before `uv build`); set
      `_layout_ = "ms"` on the packed structures in `scripts/uhid_shim.py`; run the gate on 3.15
      (expect 755 passed, no uhid DeprecationWarning).
- [x] T002 (ci) Runners, actions, Node, triggers (FR-002, FR-003, FR-004, FR-011 trigger part).
      Tests first: extend `tests/test_workflows_common.py` (every `uses:` is one of checkout@v7,
      setup-node@v7, upload-artifact@v7, download-artifact@v8, setup-uv@v10.4.2,
      action-gh-release@v3, rust-toolchain@stable; no `@v4`/`@v2`; Linux runners are exactly
      `ubuntu-26.04`, no `ubuntu-22.04`/`ubuntu-latest`; node-version 26 wherever setup-node
      is used; ci.yml and app-build.yml `push` limited to `branches: [master]` and both have
      `workflow_dispatch`; ci.yml has no hidapi step); update the matrix assertions in
      `tests/test_app_build_workflow.py` and `tests/test_app_release_workflow.py` to
      `ubuntu-26.04`. Then edit all four workflows; `app/tauri/package.json` `engines`
      (`>=26`) + `npm install --package-lock-only`. Check with pinned `actionlint`.
- [x] T003 (version) 0.1.1 (FR-005). Test first: `tests/test_app_version.py` (tauri.conf.json,
      package.json, package-lock.json root + `packages[""]`, `app/Cargo.toml` workspace version,
      `app/Cargo.lock` entries `engine-client` and `octapro-tauri` all equal; the value is
      `0.1.1`). Then bump the files (`cargo update -w` in `app/`, `npm install
      --package-lock-only` in `app/tauri`).

## Phase 2: release names

- [x] T004 (collector) `app/ci/collect_release.py` (FR-010). Tests first:
      `tests/test_collect_release.py` with a temp build tree per OS: names
      `OctaPro_0.1.1_linux-x64.{AppImage,deb,rpm}`, `OctaPro_0.1.1_macos-arm64.dmg`,
      `OctaPro_0.1.1_windows-x64.exe`; tauri-style input names with `amd64`/`x86_64`/`aarch64`
      do not leak into the output; missing expected kind, duplicate target, msi or nsis present,
      unknown os/arch, tag mismatch (`app-v0.1.2-alpha.1` vs 0.1.1), malformed tag all exit 2;
      `tag_version("app-v0.1.1-alpha.1") == "0.1.1"`; `.app` dirs ignored. Then the script
      (stdlib only, Python 3.13-compatible syntax).

## Phase 3: Windows portable exe

- [x] T005 (packer) `app/ci/pack_engine.py`. Tests first: `tests/test_pack_engine.py` (two packs
      of the same tree are byte-identical; entry names relative with `/`; exec bit kept; empty
      dir and missing `octapro-engine[.exe]` refused). Then the script.
- [x] T006 (unpack) `app/crates/engine-client/src/unpack.rs` + `zip` dependency (FR-006).
      Tests first (in the module, zips built in the test with `zip::ZipWriter`): root candidate
      order (env > LOCALAPPDATA\OctaPro\engine > temp\OctaPro\engine); first call extracts
      (`extracted=true`), second reuses (`false`); `.complete` present but exe missing ->
      re-extract; leftover `.partial-*` and incomplete dirs are cleaned; `../x` and absolute
      entries rejected without writing outside the root; unwritable first root -> second root
      used; a finished winner dir present before rename -> loser's partial removed, winner used;
      `cleanup_siblings` keeps the current key and ignores errors. Then the module, exported from
      `lib.rs`.
- [x] T007 (spawn) `process.rs`: `CREATE_NO_WINDOW` on Windows (cfg(windows) only, FR-007);
      `main.rs` `#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]`. Test:
      `cargo clippy --workspace --target x86_64-pc-windows-gnu -- -D warnings` if the target is
      installable in user space, else `cargo check` on Linux plus a code-level review note in
      the commit message (no Windows runner locally; the CI build in T010 is the proof).
- [x] T008 (shell) Engine resolution, embedding, self-test (FR-006, FR-008). Tests first:
      `src-tauri/src/engine_path.rs` unit tests (env wins; with an embedded payload the resource
      dir is ignored; without it resource > default; the `Source` reported); `selftest.rs`
      report shape test (all keys present, `ok=false` carries `error`). Then: feature
      `embedded-engine` + optional `sha2` build-dependency in `src-tauri/Cargo.toml`, `build.rs`
      (key + `include_bytes!` path, rerun-if), `engine_path.rs`, `selftest.rs`, `main.rs`
      (`--engine-selftest` before the builder; `engine_program` via `resolve`; cleanup after a
      successful start in embedded builds). Local proof on Linux: (a) normal build, `OCTAPRO_ENGINE=
      app/engine/dist/octapro-engine/octapro-engine app/target/release/octapro-tauri
      --engine-selftest` exits 0; (b) `OCTAPRO_ENGINE_ZIP=<pack of the Linux freeze> cargo build
      --release -p octapro-tauri --features embedded-engine`, copy the binary to an empty dir,
      two self-tests with a fresh `OCTAPRO_ENGINE_CACHE`: `embedded/extracted=true` then
      `extracted=false`. Record both reports in the commit message.

## Phase 4: workflows

- [x] T009 (release wf) `app-release.yml` build steps per plan "Shared build sequence" (FR-006,
      FR-009, FR-010, FR-011) and release body (FR-012 limits). Tests first in
      `tests/test_app_release_workflow.py`: no `msi`/`nsis` kinds and no inline rename loop;
      `pack_engine.py`, `--no-bundle --features embedded-engine` only in a Windows-conditioned
      step; `collect_release.py` called with `--tag`; self-test step present (Windows: two runs,
      `Start-Process`, `-Wait`, `OCTAPRO_ENGINE_CACHE`; Linux/macOS: `OCTAPRO_ENGINE`); release
      body mentions WebView2, SmartScreen, glibc/26.04, Windows HID; upload name
      `installers-${{ matrix.os }}`; publish still writes SHA256SUMS and keeps the pre-release
      expression and permissions.
- [x] T010 (build wf) `app-build.yml` same sequence without `--tag` (FR-011). Tests first in
      `tests/test_app_build_workflow.py`: self-test and collector present; still no test suites
      (forbidden-word list unchanged; `selftest` is allowed); uploads `engine-` and `app-`
      artefacts; triggers per T002; a test that the build step names of app-build and
      app-release match (except the tag-only steps).

## Phase 5: docs and wrap-up

- [x] T011 (docs) FR-012: `app/README.md` (Releases, CI, prerequisites: Python 3.15 via uv, Node
      26; Windows portable: cache dir, removal, WebView2 link, SmartScreen, AV advice; Linux
      distribution limit; trigger dedupe; self-test), `README.md` Development (Python 3.15, bump
      rule), `CLAUDE.md` (toolchain line, layout: `app/ci/`, Autoflow CI column "ubuntu-26.04 +
      macOS, Python 3.15"), constitution 1.1.2 (toolchain Python 3.15, Node 26 LTS; version line
      and Last Amended), `specs/005-app-alpha-release/spec.md` one-line pointer that 006
      replaced the msi/NSIS and naming parts.
- [x] T012 (review) Full gates on 3.15 (ruff, mypy, pytest, `app/vm/check.sh`, actionlint);
      acceptance item 2 grep; public-repo review of the branch diff (no binaries, no zips, no
      local paths); spec status stays implementing.
- [ ] T013 (vm-run) Host build (`app/vm/build.sh engine` then `tauri`), push artefacts, run
      `app/vm/run-all.sh` (constitution: VM end-to-end with screenshots before merge); stop the
      VM afterwards.
- [ ] T014 (dry run, root agent) Push the branch; run `app-release.yml` and `app-build.yml` via
      `workflow_dispatch` on the branch; all three OS green, no Node 20 deprecation annotation in
      the run (check-runs / annotations via `gh api`), artefacts contain exactly the five
      `OctaPro_0.1.1_<os>-<arch>` files, Windows self-test log shows run 1 `extracted=true` and
      run 2 `extracted=false` (record `extract_ms` in research.md); fix what fails (new commits,
      re-run). Then PR (ci.yml + app-build each run once per commit), squash merge, tag
      `app-v0.1.1-alpha.1` on master, verify the pre-release (five files + SHA256SUMS.txt,
      notes with the limits); delete branch and worktree; spec status done.
