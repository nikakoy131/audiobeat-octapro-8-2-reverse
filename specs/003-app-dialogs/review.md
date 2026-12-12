# Public-repo review (constitution, Principle I) - feature 003

Reviewed 2026-12-12 by the implementing agent on the outgoing diff
(`git diff origin/master...HEAD`) plus untracked files (none).
This is a model-based review, not the owner's approval; nothing has been pushed.

## Checked

- **Commit identity**: every commit is `nikakoy <nikakoy131@users.noreply.github.com>`; no personal
  e-mail address anywhere in the diff.
- **Secrets**: scanned the added lines for password, secret, token and key patterns; nothing but
  documentation sentences and npm lock-file package names.
- **Personal data**: no `/home/...` paths, user names, host aliases, LAN or private IP addresses,
  MAC addresses or serial numbers in added lines (grep over the whole diff for the local user
  name, `fwlab`, `192.168.`, mail domains: no hits).
- **Vendor material**: no EXE, firmware image, archive, pcap, reference screenshot, crop,
  side-by-side or blend image in the diff; `app/vm/assert_untracked.sh` passes (nothing under
  `app/vm/out/` is tracked). Reference screenshots of the original app stay in the git-ignored
  `app/vm/out/ui-reference/` and in the owner's local `_ui-reference` folder.
- **Texts copied from the original**: only short functional UI labels that the contract lists
  ("Save as built-in sound effects:", "Save as a computer file:", "Load built-in sound:", "Load the
  computer file:", "CH7 Bridges with CH8", "Sensitivity 6V/20V/36V", menu entry names). Longer
  sentences (warnings, captions, dialog titles, the EQ reset question) are our own wording
  (research.md D7).
- **Measured numbers**: `app/shared/layout.json` gained numeric rectangles and colours measured by
  us from the original's screenshots (no images committed).
- **Dangerous paths**: the app has no factory-reset, firmware-update or raw-packet path; Factory
  Reset is a permanently disabled menu entry with no handler. The Tauri capability file adds only
  the dialog plugin's save/open permissions and the documents-folder lookup
  (`tests/test_tauri_capabilities.py` pins the list).
- **Wording**: neutral wording checked in the added lines (see the constitution rule).
- **Constitution and Autoflow section**: not edited (CLAUDE.md "Project Layout" only).

## Deliberately left out of the repository

- Reference screenshots of the original app and all derived images, every screenshot of our own
  window, scenario logs and metrics (`app/vm/out/`, git-ignored), the VM image and ssh config.
- The matrix RST "Clear / Default" effects: the original asks first and I never confirmed a
  state-changing dialog, so the effect is not captured and our RST stays inactive. It is listed as
  the deliberate difference `rt_rst` in `app/shared/layout.json` (spec FR-008).

## Open items for the owner

- Matrix RST (Clear / Default): needs a deliberate capture, then a small follow-up.
- The Language sub-menu opens to the left of the menu in our window (the original's opens outside
  the 1200 px window); listed as a deliberate difference.
- macOS and Windows stay build-only; the GTK file chooser was driven in the Linux VM only.
