# Public-repo review (constitution, Principle I) - feature 002

Reviewed 2026-12-11 by the implementing agent on the full outgoing diff
(`git diff origin/master...HEAD`, 276 files, 85 commits; at review time the branch was stacked on
the then-unmerged feature 001, so the diff also contained it) plus untracked files (none).
This is a model-based review, not the owner's approval; nothing had been pushed at review time (merged afterwards as PR #12).

## Checked

- **Commit identity**: all 85 commits are `nikakoy <nikakoy131@users.noreply.github.com>`; no
  personal e-mail address anywhere in the diff.
- **Secrets**: scanned the added lines for password, secret, token, API key patterns. Only
  documentation sentences (the "never publish secrets" rules, spec-kit template text) and npm
  lock-file package names (`js-tokens`) match. The workflow uses `permissions: contents: read`
  and no secrets.
- **Personal data**: no `/home/...` paths, no user names, no LAN or private IP addresses, no MAC
  addresses or serial numbers in added lines. The only host-like string is the local VM alias
  `fwlab` (an ssh alias read from the git-ignored `vendor/vm/ssh_config`; the config itself is
  not in the diff).
- **Vendor material**: `app/vm/assert_untracked.sh` passes (nothing under `app/vm/out/` is
  tracked). The only binary files in the diff are the 15 Tauri scaffold icons from feature 001.
  No EXE, firmware image, archive, pcap, reference screenshot, crop, side-by-side or blend image.
  The window's artwork is drawn in `app/tauri/src/views/assets.ts` (inline SVG written for this
  project: "OP" ring mark, top-view car, speaker, arrows, markers, check mark). Texts are the
  device's functional labels (Route, Option, Bridge, Save, Call, PEQ, Pass, RST, Link>>) and the
  product name used descriptively, as elsewhere in the repository.
- **Measured reference numbers**: `app/shared/layout.json` carries numeric rectangles measured
  by us from the original's screenshots (`origin` field says so); the screenshots themselves
  stay in the git-ignored `app/vm/out/ui-reference/`.
- **Wording**: the word "crack" appears only in the sentences that forbid it (constitution,
  CLAUDE.md Autoflow section, earlier review notes). Not used in names, branches, commits.
- **Constitution and Autoflow section**: not edited by this feature (CLAUDE.md "Project Layout"
  only).

## Deliberately left out of the repository

- Reference screenshots of the original app and every derived image (crops, `side-by-side.png`,
  `blend.png`): local only under `app/vm/out/` (git-ignored).
- All scenario output, screenshots of our own window, logs, metrics JSON of VM runs
  (`app/vm/out/`), the VM image and ssh config (`vendor/vm/`), vendor EXE and firmware.
- Run summary `summary.md` files (they link to local screenshots).

## For the owner's attention

- (Historical) The stacked diff was large because it included feature 001; feature 001 was merged
  first as PR #11.
- `app/vm/ref/walk.json` (from feature 001) lists click coordinates and labels of the original's
  dialogs; it contains no vendor text beyond short menu names. Unchanged by this feature.
