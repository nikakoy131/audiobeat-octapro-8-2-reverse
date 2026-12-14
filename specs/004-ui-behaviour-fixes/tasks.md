# Tasks: UI behaviour fixes (feature 004)

Rules: tests first in each phase; small commits (Conventional Commits, noreply identity, trailer);
never push; one heavy job at a time. Progress: `.specify/scripts/bash/progress.sh 004-ui-behaviour-fixes task-done "..."`.

## Phase 1: protocol and engine (Python)
- [ ] T001 (engine) Tests: 19.6..20600 crossover range, EQ freq min 19.7, Q max 15, CMD 0x2c builder with the
      example from research.md, group-table leader entry, AmpState applies 0x2c, engine `channel.set_gains`
      and `link.set` leaders, golden transcripts.
- [ ] T002 (engine) Implement constants, `build_gain_vector`, `build_link(groups, leaders)`, AmpState 0x2c,
      engine methods (additive, api_version stays 1), engine-api contract, PROTOCOL.md, CLAUDE.md note.
## Phase 2: UI logic (vitest)
- [ ] T003 (ui) Tests: filters (19.6, linear scale, coupling, parse), links (leaders, dissolve, mirror, plan),
      keyboard helpers, dropdown keyboard, EQ keys.
- [ ] T004 (ui) Implement format/scales/store/writer changes (FR-003, FR-006 logic).
## Phase 3: UI views
- [ ] T005 (ui) Dropdown (FR-001): geometry, colours, hover, keyboard.
- [ ] T006 (ui) Value boxes, faders, sliders, EQ, delay keyboard/wheel/focus (FR-002, FR-005, FR-007).
- [ ] T007 (ui) Phase/gain block geometry and colours, layout.json (FR-004), link row, member CH buttons,
      locked speaker combos (FR-006).
## Phase 4: VM
- [ ] T008 (harness) New scenarios mixer-keyboard, dropdown geometry, mixer-xover and mixer-link
      extensions; run-all; update fidelity baselines deliberately.
- [ ] T009 (vm-run) Build on the host, push, run every scenario, collect screenshots.
## Phase 4b: second owner round (report 2: slopes, speaker type, route keys)
- [x] T012 (curve) Tests first, then replace the textbook HPF/LPF curve with the original's drawing model in
      `src/octapro/protocol/response.py` and `app/tauri/src/eq-math.ts` (fixed-corner RBJ biquad, Q by type,
      x slope/12, k-stretch, 512-point grid, OFF flat); regenerate `eq_curve.json`; pinned numbers from the
      pixel fit; docs say it is the original's DRAWING model, not the amp's DSP response (FR-008).
- [x] T013 (speaker) Tests first, then `set_speaker` in `store.ts` shows the table frequencies (HF 2200/OFF, MF
      300/2200, LF OFF/300, MHF 600/OFF, MLF OFF/1600, FF OFF/OFF), keeps slope and type, still sends only the
      speaker-type packet; emulator behaviour pinned and documented as unverified on hardware (FR-009).
- [ ] T014 (route) Tests first, then the route-matrix keyboard and wheel (Up/Down, wheel, Tab/Shift+Tab, Return
      keeps focus, re-send on Return/blur, decimals rounded, #616161 cell) and a VM scenario `route-keyboard`
      with packet checks and screenshots (FR-010).
- [ ] T015 (vm-run) Build on the host, run the new and changed scenarios, then the full `run-all.sh`.

## Phase 5: wrap-up
- [ ] T010 (docs) app/README.md, layout.json deliberate_differences, specs 002/003 notes, review.md.
- [ ] T011 (review) Full gates: ruff, mypy, pytest, app/vm/check.sh, vitest, run-all.sh; public-repo review.
