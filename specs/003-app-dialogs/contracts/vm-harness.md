# Contract: VM harness for the dialogs (extends the 001/002 harness in `app/vm/`)

Unchanged rules (research.md A6): builds on the host, artefacts pushed with `push-artifacts.sh`,
the VM only runs the emulator, wine and built binaries; no toolchain installs in the VM; never run
the emulator on the host; never touch the other VM on the host; one heavy job at a time; Linux
only. Output in the git-ignored `app/vm/out/<run_id>/<scenario>/`.

## Scripts (changed or new)

| script | change |
|---|---|
| `app/vm/packetcheck.py` / `check_packets.py` | helpers `routing_rmw`, `bridge_set`, `preset_recall_seq`, `dat_import`; kind `dump_values` (data-model.md "Harness records"); `routing_rmw` replays the log's earlier OUT packets through `AmpState.from_replay_table(<the emulator's replay table>)` on the host |
| `app/vm/routemap.py` (new) | parses a `ref-dialogs` shim log (`### <label>` markers) into `route-map.json` (data-model.md RouteMap); pure, offline-tested |
| `app/vm/fidelity.py` | `compare()` filters elements by `baselines`; `--baseline` accepts the new names; `visualdiff` uses `fidelity.regions[<baseline>]` when present |
| `app/vm/visualdiff.py` | `score_regions(ours, ref, regions=None)` (default = current `REGIONS`) |
| `app/vm/geom.py` | `element <id>` works for dialog ids; new `rtcell --ch N --col C` (centre of a matrix cell), `psbtn --slot N` |
| `app/vm/run-all.sh` | appends `dialog-route dialog-presets dialog-bridge dialog-option dialog-eq-reset dialog-files dialogs-fidelity` to the 002 list |
| `app/vm/scenarios/mixer-common.sh` | `type_into <label> <shot> <element-id> <text>` (click, ctrl+a, type as the last argument, Enter), `copy_back <guest-file> <name>` (copies a guest file into the run folder) |
| `app/vm/assert_untracked.sh` | unchanged; run after `ref-dialogs` and before every commit touching `app/vm/` |

## Scenarios

Our-app scenarios launch the app exactly as in 002 (`launch_app`), take one screenshot per step via
`act.sh`, snap the layout dump where read-back is checked, and close with `wm_close.py`. Every
`.expect.json` keeps the channel-0 guards. Coordinates only from `geom.py`.

| name | story | steps (one screenshot each) | expectations |
|---|---|---|---|
| `ref-dialogs` | research C4/C5 (original app, wine) | connect (click its button, close the tips window) → click EQ RST → screenshot → close/cancel (never confirm) → Route → screenshot → click a cell (edit state) → Escape → low source High Level, type 37 into CH3 IN-3 → Low Level, 38 into CH4 IN-4 → Opt, 39 into CH5 IN-5 → USB, 40 into CH6 IN-6 → click matrix RST → screenshot → if a dialog opened: cancel → Route off | `routemap.py` writes `route-map.json` (bank per source, RST behaviour, EQ RST dialog yes/no); results copied by hand as plain values into `layout.json route` and research C4/C5; screenshots local only |
| `dialog-route` | US1 | Route on → (low High Level) CH3 IN-3 type 40 → CH2 BT-R type 0 → type 150 into CH1 USB-L (clamped 100) → type "abc" into CH1 IN-1 (reverted) → low source Low Level → CH9 IN-1 type 25 → Route off → Route on (read-back) → CH1 fader drag (strips still work) | `builder_packets` with `routing_rmw` (3, {HL-3: 40}), (2, {BT-R: 0}), (1, {USB-L: 100}), `build_source_low(1)`, (9, {LL-1: 25}); `dump_values` after reopen: `rt_cell_3_3` "40", `rt_cell_2_8` "0", `rt_cell_9_1` "25"; no routing packet for the "abc" step |
| `dialog-presets` | US2 | open Save (M2 lit) → M3 → open Save (M3 lit) → close → CH1 fader to −20 → open Call → M3 → (window re-read) → open Call → × | `build_preset_save(3)`, `build_channel_gain(1, …)`, `preset_recall_seq(3)`; READ_BLOCK of all channels after the recall; `dump_values` `ps_active` "M3", CH1 gain box back to its seed value |
| `dialog-bridge` | US3 | tick CH2 link (CH1 selected) → Bridge → tick → Cancel → Bridge → tick → OK (links cleared) → Bridge (box ticked) → OK unchanged → Bridge → untick → OK | `build_eq_pass(2, …)`, `build_link([[1,2]])`, then `bridge_set(true)`, `bridge_set(false)`; exactly two bridge packets in the log; `dump_values` `link_2` unticked after bridging |
| `dialog-option` | US4 | Option → hover Language (sub-menu) → click Ukrainian (nothing) → click Factory Reset (nothing) → Escape → Option → Sensitivity → tick 20V → tick 36V → × → Option → Noise gate → Get → type −80 → Set → type "x" → Set (reverted) → ON/OFF → × → Option → Noise gate (field shows −80.0 after Get) → Get → × → Option → Firmware Version → × → Option → Software Version → × | `build_sensitivity(1)`, `build_sensitivity(2)`, `build_noise_gate_get()`, `build_noise_gate_set(-80.0)`, `build_noise_gate_onoff(false)`, `build_noise_gate_get()`; `count_cmd` CMD 0x08 sub 0x12 max 1; `dump_values` `ng_field` "-80.0" after the second Get, `fw_text` = the emulator's firmware text; factory-reset guard |
| `dialog-eq-reset` | US5 | set CH1 band 12 to +3 dB (drag) → RST → Cancel → RST → Current → set CH2 band 5 +2 → RST → All | `build_eq_reset(1)` once, `build_eq_reset(255)` once, READ_BLOCK CH1 after the first, all channels after the second; `dump_values` CH1 band 12 gain "0.0" |
| `dialog-files` | US6 | Save → Export → system dialog (screenshot) → type `/tmp/octapro-export.dat` → Enter → result line → × → CH1 fader to −30, CH2 speaker type HF → Call → Import → system dialog → type the same path → Enter → progress/result → × → (re-read) | exported file copied back (`copy_back`) and parsed on the host (2387 bytes, 10 channels); `builder_packets` helper `dat_import` with the copied file; `dump_values` CH1 gain and CH2 speaker type back to the exported values |
| `dialogs-fidelity` | US7 | for each baseline (route, option_menu, language, sensitivity, noise_gate, fw_version, sw_version, bridge, save, load, eq_reset): open it, snap dump, screenshot, close | `fidelity.py --baseline <name>` passes for every baseline; `visual.md` per baseline; side-by-side/blend images local only |
| `mixer-eq` (changed) | 002 US3 | its RST step now opens the choice and picks Current | unchanged packets (`build_eq_reset(1)`) |

Original-app scenarios never confirm a dialog that changes device state (factory reset, bridge,
save, load, EQ reset, import); their screenshots go to `app/vm/out/ui-reference/<run_id>/`, never
committed. Typing into matrix cells and switching the low source in the original only changes the
emulated amp.

## Output layout

Unchanged, plus per our-app dialog scenario `dump-<name>.json`, copied-back files
(`octapro-export.dat`), and for `dialogs-fidelity` one folder per baseline with `fidelity.json`,
`fidelity.md`, `visual.json`, `visual.md`, `side-by-side.png`, `blend.png`.
