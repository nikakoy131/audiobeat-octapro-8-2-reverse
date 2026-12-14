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
## Phase 5: wrap-up
- [ ] T010 (docs) app/README.md, layout.json deliberate_differences, specs 002/003 notes, review.md.
- [ ] T011 (review) Full gates: ruff, mypy, pytest, app/vm/check.sh, vitest, run-all.sh; public-repo review.
