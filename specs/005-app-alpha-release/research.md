# Research: release workflow design (feature 005)

- **Tags.** `release.yml` owns `v*` (CLI wheel). The app uses `app-v*` so neither workflow fires
  for the other's tag. A `-` in the tag (`app-v0.1.0-alpha.1`) marks a pre-release:
  `prerelease: ${{ contains(github.ref_name, '-') }}` (a boolean expression; softprops accepts it).
- **Build steps** mirror `app-build.yml` (known to work on all three OS): `uv sync --group freeze`,
  PyInstaller spec, Node 26, stable Rust, `npm ci && npm run tauri build`. Bundles land in the
  Cargo workspace target, `app/target/release/bundle/{appimage,deb,rpm,dmg,msi,nsis}`.
- **Version.** hatch-vcs honours `SETUPTOOLS_SCM_PRETEND_VERSION`; `0.1.0-alpha.1` is normalised
  by packaging to `0.1.0a1`. It is only set on tag runs (`fetch-depth: 0` otherwise gives the
  git-describe version).
- **Collecting files.** bash glob loop with `[ -f ]` skips patterns that match nothing (each OS
  produces a different subset); the job fails if nothing was collected. Tauri already puts the
  architecture in file names (`_aarch64.dmg`, `_amd64.deb`), so files are not renamed (an earlier
  draft appended `uname -m` to the dmg, giving a doubled arch). Names keep the tauri.conf version.
- **AppImage.** `APPIMAGE_EXTRACT_AND_RUN=1` lets linuxdeploy run without FUSE on the runner.
- **Publish.** `download-artifact@v4` with `pattern: installers-*` and `merge-multiple: true` puts all
  files in one directory; `sha256sum *` runs before the redirect creates the sums file.
  `softprops/action-gh-release@v2` with both `body` and `generate_release_notes` appends the
  generated notes after our body.
- **Permissions.** Workflow default `contents: read`; only `publish` has `contents: write`.
  No secrets are used (unsigned builds).
- **Risk.** macOS and Windows builds have never been run by this workflow; the dry run (T003) is
  the first real test. The macOS job is a known flake (re-run failed jobs).
