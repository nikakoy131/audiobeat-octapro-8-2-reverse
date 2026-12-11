# Contract: VM harness for the main window (extends the 001 harness in `app/vm/`)

The harness stays a thin wrapper over the existing local QEMU VM (research.md A6): builds on the
host, artefacts pushed with `push-artifacts.sh`, the VM only runs the emulator, wine and built
binaries; no toolchain installs in the VM; never run the emulator on the host; never touch the
other VM on the host. All tests and scenarios are Linux-only.

## Scripts (changed or new)

| script | change |
|---|---|
| `app/vm/build.sh <engine\|tauri\|all>` | `slint` target removed |
| `app/vm/push-artifacts.sh`, `measure.sh`, `run-all.sh` | Slint parts removed; `run-all.sh` runs: `harness-selftest smoke-cli engine-linux mixer-connect mixer-strips mixer-eq mixer-xover mixer-source-delay mixer-link mixer-fidelity`, then writes `summary.md` (one section per scenario: result, packet check, links to every screenshot) |
| `app/vm/geom.py` | reads `layout.json` v3: `element <id>` (centre), `point --freq --gain`, `fader --ch N --db X` (Main: `--ch 0`), `slider --band N --db X`, `xslider --kind hpf\|lpf --hz F`, `cell --row q\|gain\|freq --band N`, `marker --k K` |
| `app/vm/packetcheck.py` / `check_packets.py` | new expectation kinds `builder_packets`, `count_cmd` (data-model.md) |
| `app/vm/fidelity.py` (new) | `fidelity.py --dump <layout-dump.json> --layout app/shared/layout.json [--ref-dir DIR --ours <png> --out DIR]`: compares rectangles (pure function, offline tests), writes `fidelity.json` + `fidelity.md`; with images, writes `side-by-side.png` and `blend.png` (stdlib PNG; local-only output) |
| `app/vm/crop.py` (new) | zoomed crops for measuring (research.md C13) |
| `app/vm/expected_values.py` (new) | runs on the host: decodes `docs/replay_table.json` (through the fake-device fixture and the project's parsers) and prints the texts the window must show for every value id, in the app's formats (offline-tested) |
| `app/vm/assert_untracked.sh` | unchanged; run after every reference scenario and before every commit touching `app/vm/` |

Environment: as in 001, plus `OCTAPRO_UI_REF` (local directory with the original's baseline
screenshots; default: newest `app/vm/out/ui-reference/<run_id>/` holding
`15-eq-band-selected.png`).

## Scenarios

Every our-app scenario: launch `octapro-tauri` with `OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE=…
WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1`, wait for the window titled `OctaPro`,
`xdotool windowmove 0 0`, `windowfocus`, spend one inert click, wait for the green button
(`pixel.py` on `connect`), then the steps (each via `act.sh` with a screenshot); close with
`wm_close.py`. Coordinates only from `geom.py`. Every `.expect.json` contains `absent_addr`
`{cmd: "0x0a", addr: "0x00b7"}` and the channel-flag-at-0 guard (`{cmd: "0x05", addr: "0x00b7",
selector: "0x01"}` absent).

| name | story | steps (one screenshot each) | expectations |
|---|---|---|---|
| `mixer-connect` | US1 | open → connected and populated (button green by pixel check; the layout dump's `values` — gain boxes, speaker types, phase boxes, Main box, EQ table of CH1, filter boxes, delays — equal `app/vm/expected_values.py`'s output, which decodes the same replay table with the project's parsers on the host) → stop emulator → red, click a fader (no packet) → restart emulator → green, values re-read → click button → red, wait 5 s (no reconnect) → click → green → close (no engine process left) | READ_BLOCK for all ten channels after each connect; no write packets at all |
| `mixer-strips` | US2 | CH2 fader drag to −20 → CH2 gain box type −7.5 → CH3 mute → CH3 unmute → CH3 solo on → solo off → CH6 phase → CH5 speaker MHF → Main fader drag → Main box type 3 → Main mute on/off → CH4 select | `builder_packets` for each write in order (last CH2 gain −7.5, `solo_packets(3, …)`, `build_phase(6, True)`, `build_speaker_type(5, 4)`, `build_mute(0, True/False)`, master volume 3.0); `count_cmd` for CH2 gain ≤ 1 per 33 ms |
| `mixer-eq` | US3 | open → select band 12 → drag band 12 +3 dB → right arrow ×2 → wheel ×3 → table Gain of band 5 type 15 (clamped 12) → table Freq of band 20 type 2000 → drag slider band 8 to −6 → Pass on → Pass off → RST → tick CH3 in graph list (overlay) → select CH5 → drag band 12 on CH5 | `last_eq_band` per edited band; `builder_packets` for pass on/off and `build_eq_reset(1)`; overlay sends nothing; CH5 packets at `0x05b7`; curve check on CH5 at 250 Hz (+3 dB) |
| `mixer-xover` | US4 | HPF type ▶ → HPF slope pick 36 → HPF slider drag → HPF box type 80 → LPF slider to right end (OFF) → LPF type ◀ | `builder_packets` with `build_hpf/build_lpf` values; last LPF 20600 Hz |
| `mixer-source-delay` | US5 | low source → Optical → high source → USB disk → unit CM → CH1 marker value type 1.5 → unit IN → CH2 value type 0.5 → unit MS → CH3 value type 25 (clamped 20.01) → click marker 4 | `build_source_low(2)`, `build_source_high(1)`, `build_delay_unit(1/2/0)`, `build_channel_delay(1, 1.5/34.0)`, inch conversion per `layout.json`, `build_channel_delay(3, 20.01)` |
| `mixer-link` | US6 | CH1 selected → tick CH2 → tick CH3 → CH1 phase toggle → untick CH3 → untick CH2 | sequence equal to research.md A7: `build_eq_pass(2, b)`, `build_link([[1,2]])`, `build_eq_pass(3, b)`, `build_link([[1,2,3]])`, `build_phase(1, …)`, `build_link([[1,2]])`, `build_link_reset()` |
| `mixer-fidelity` | US7 | disconnected window (engine with no emulator) → connected window with CH1 and band 1 selected; each with layout dump | `fidelity.py` passes for both baselines; side-by-side and blend images written |
| `metrics-app` | SC-003..005 | 5 launches, idle 10 s, drag loop 10 s | `metrics/app.json` within targets |
| `ref-delay-map` | research C9 | original app under wine: connect (click its button, close the tips window), for k = 1..10 double-click marker k's value, type `k/10` (MS), Enter; tick IN, type 1 into marker 1, Enter; tick MS | log gives channel per marker and the ms value for 1 inch; result written to `delay-map.json` (local) and copied by hand into `layout.json` as plain numbers |

Note for `mixer-eq`: the emulator does not flatten the bands on RST (it only logs the packet), so
the re-read after RST shows the unchanged bands; the scenario checks the reset packet and the
following READ_BLOCK of the channel, not a flat curve.

Original-app scenarios (`ref-original`, `ref-delay-map`) never confirm a dialog that changes
device state (factory reset, bridge, save, call, firmware upgrade); their screenshots go to
`app/vm/out/ui-reference/<run_id>/` and are never committed.

## Output layout

Unchanged from 001 (`app/vm/out/<run_id>/<scenario>/NN-<step>.png`, `steps.jsonl`, `shim.log`,
`packets.txt`, `summary.json`), plus `layout-dump.json`, `fidelity.json`, `fidelity.md`,
`side-by-side.png`, `blend.png` for `mixer-fidelity`, and `summary.md` per run.
