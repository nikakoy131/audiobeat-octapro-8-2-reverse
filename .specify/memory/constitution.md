# octapro Constitution

## Core Principles

### I. Public Repository First (NON-NEGOTIABLE)
This repository is public. Before every push and every PR create/update, the full outgoing diff
(`git diff origin/master...HEAD`) and all new untracked files MUST be reviewed for material that
must not be published. The following MUST NEVER be published: secrets, tokens, keys and passwords;
personal data (real name, personal email, home paths, hostnames, LAN IPs, MAC/BLE addresses and
serial numbers of the owner's devices, photos); proprietary vendor material (vendor EXEs, `.FW`
images, decrypted firmware, vendor archives); session transcripts, local tool configuration and
scratch output. `vendor/` is local-only and MUST NOT be force-added. Commits MUST use the GitHub
noreply identity. A model-based review is sufficient; the agent MUST ask the user only when unsure.
The PR description MUST record what was checked and what was deliberately omitted. Prefer
publishing reproducible scripts and hashes over third-party binaries.
Rationale: published history cannot be reliably retracted.

### II. Neutral Wording
Names, docs, branches, commits and PRs MUST use "reverse engineering", "discovery" or "analysis".
The word "crack" MUST NOT be used.

### III. Quality Gate Before Push
`uv run ruff check src tests`, `uv run mypy src` and `uv run pytest` MUST all be clean before any
push. When a change touches `app/`, the app gate MUST also be clean: `cargo fmt --check`,
`cargo clippy --workspace -- -D warnings` and `cargo test --workspace` in `app/`, and
`npm ci && npm run typecheck && npm test` in each npm project under `app/`. Tests MUST be
offline, need no device, and run on Linux. Toolchain: Python 3.15, `uv`, line length 100; Rust
stable; Node 26 (LTS). New behaviour MUST come with a test.

### IV. Evidence-Backed Protocol
`PROTOCOL.md` is the canonical protocol reference. Every protocol claim MUST be backed by a
capture, a live emulator verification, or a vendor-app differential check
(`scripts/diff_app_capture.py`). Unexpected bytes MUST go through `warn_unknown` research logging.
Docs MUST be updated in the same change as the code or finding they describe; superseded claims
MUST be corrected or marked historical, never left silently stale.

### V. Safe-by-Default CLI
`write` and `probe` commands MUST be dry-run by default; only `--commit` sends. Builders MUST
enforce the vendor app's value ranges. CMD `0x0a` MUST NOT be sent to channel 0, and a channel
flag MUST NOT be sent to channel 0 (factory reset).

### VI. Emulated Hardware Only
Real amp hardware is not connected to the agent. Any command, including `--commit` writes and
`probe`, MAY be run against the emulated setup (`scripts/uhid_shim.py` in the local QEMU VM). The
shim MUST NOT be run as root against the host's `/dev/uhid`. Hardware-only verification is recorded
as unverified until the user confirms it.

### VII. Controlled Delivery
Single repo, default branch `master`; changes land through PRs, squash-merged via `gh api` REST
only, with CI green: the test workflow (GitHub Actions, ubuntu + macOS, Python gate) and the
build-only app workflow (ubuntu, macOS, Windows), whose macOS and Windows jobs only compile and
package the app and do not run tests. A release is made only by pushing a tag: `v*`
for the CLI wheel, `app-v*` for the desktop installers (pre-release when the tag has a `-`
suffix). Tags MUST NOT be pushed unless the task is a release the user asked for. Default approval mode is full-auto; the agent
MUST stop and ask when a spec cannot be implemented as written, after repeated real failures, on
data-loss or security risk, or when the public-repo review (Principle I) is unsure.

## Additional Constraints

- Transports: USB HID control transfers (interface 4) via libusb/pyusb on Linux and macOS, the
  Linux HID layer (hidraw; used with the emulator), and Bluetooth LE (`bleak`, lazy import); all
  MUST carry the identical protocol. The desktop app under `app/` MUST NOT duplicate packet
  layouts; it talks to the Python core through the versioned engine API. App changes are tested
  on Linux only and MUST pass a VM end-to-end run on the emulator with screenshots before merge.
  Screenshots of the original vendor app are proprietary reference material: local-only, never
  committed.
- Research scripts in `scripts/` are not CI-linted but MUST follow Principle I.
- Device identifiers in code (VID `0x8888`, PID `0x1234`) are protocol facts, not personal data.

## Development Workflow

Feature work uses Spec Kit (specify → plan → tasks → implement) on a branch named after the spec
folder (`NNN-short-name`). Progress is logged with `.specify/scripts/bash/progress.sh`. Every PR
MUST pass the Quality Gate (III) and the public-repo review (I) before merge.

## Governance

This constitution supersedes other practices. Amendments are made by a PR that updates this file,
states the version bump, and fixes any dependent docs (`CLAUDE.md` Autoflow section). Versioning is
semantic: MAJOR for removed or redefined principles, MINOR for added or materially expanded
principles, PATCH for clarifications. Every PR review MUST check compliance with the principles;
deviations MUST be justified in the PR description. Runtime guidance lives in `CLAUDE.md`.

**Version**: 1.1.2 | **Ratified**: 2026-12-10 | **Last Amended**: 2026-12-14
