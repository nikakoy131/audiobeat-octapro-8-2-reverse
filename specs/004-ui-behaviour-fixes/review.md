# Public-repo review (constitution, Principle I) - feature 004

Reviewed 2026-12-14 by the implementing agent on the outgoing diff
(`git diff origin/master...HEAD`) plus untracked files. This is a model-based review, not the
owner's approval; nothing has been pushed.

## Checked (updated after report 2: curve, speaker type, route keys)

- **Commit identity**: commits use the project's noreply identity; no personal e-mail in the diff.
- **Secrets**: no tokens, keys or passwords in added lines.
- **Personal data**: no home paths, user names, host aliases, LAN addresses, MAC addresses or
  serial numbers in added lines.
- **Vendor material**: no EXE, firmware, archive, pcap, reference screenshot or derived image;
  `app/vm/assert_untracked.sh` passes (`app/vm/out/` is git-ignored).
- **Measured numbers**: layout.json gained numbers and colours measured from the original's
  screenshots (no images committed). The member CH-button colour is an approximation.
- **Protocol**: new CMD 0x2c (all ten gains) is documented from the capture report example, tested
  offline and in the emulator only; it is not verified on real hardware.
- **Dangerous paths**: none added (no factory reset, firmware or raw-packet path in the app).
- **Wording**: neutral wording checked in added lines and spec files.
- **Curve model (T012)**: the HPF/LPF drawing model was found by disassembling the vendor EXE locally;
  only the derived numbers (Q 0.64/0.72/0.67, the frequency map, the grid) and a reference
  implementation are committed. No EXE bytes, disassembly listings, pixel crops or screenshots.
- **Speaker table (T013)**: eight frequency values read from packets the original sent to the emulator.
- **Route keys (T014)**: behaviour description only; the new scenarios commit scripts and expectations,
  not screenshots.

## Deliberately left out

- All screenshots, scenario logs and the behaviour report (local only).
- Hardware verification of CMD 0x2c and the leader-entry link table (no amp connected).

## Open items for the owner

- Confirm CMD 0x2c and leader semantics on a real amp.
- Whether the amp itself applies the speaker-type frequency table (`write speaker-type -t hf`, then `read`
  the HPF frequency); the app mirrors the original's display either way.
- The crossover curve is the original's DRAWING model, not the amp's real DSP response.
- Refine the member CH-button colours from a sample of the original.
