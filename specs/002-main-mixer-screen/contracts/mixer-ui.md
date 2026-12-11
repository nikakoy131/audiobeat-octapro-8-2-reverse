# Contract: main mixer window UI (geometry, behaviour, look)

The numbers live in `app/shared/layout.json` (version 3, single source); this file explains them.
The window's content area is **1200 × 700 logical pixels**, not resizable, identical in size and
coordinate system to the original main window (research.md A7, C1). Reference rectangles are our
own measurements of the original's reference screenshots (window-relative; the original window
sits at offset (200, 150) of the 1600 × 1000 capture). T010 re-measures them before UI work.

## Element list (compared by the fidelity check; tolerance 4 px unless stated)

Ids are the `data-layout` attributes / dump keys. `n` = 1..10, strip pitch 88 px, EQ column pitch
31 px. Rectangles `x, y, w, h`.

| id | reference rect | control / behaviour |
|---|---|---|
| `logo` | 15, 20, 155, 25 | our neutral mark + "OctaPro 8.2" (deliberate difference D2: different artwork, same box) |
| `status` | 1100, 2, 96, 24 | status text (D1: replaces the window buttons) |
| `route` | 958, 2, 124, 21 | inactive pill "Route" |
| `connect` | 210, 26, 127, 24 | connection button (FR-005) |
| `device` | 345, 26, 97, 24 | device drop-down "USB1".."USBn" |
| `hi_ind` / `hi_label` / `hi_select` | (503, 35, 12, 12) / (522, 33, 75, 16) / (608, 28, 87, 22) | high source: indicator, label, drop-down Bluetooth / USB disk |
| `lo_ind` / `lo_label` / `lo_select` | (706, 35, 12, 12) / (725, 33, 70, 16) / (801, 28, 126, 22) | low source: High Level / Low Level / Opt / USB; follows `event.knob.source` |
| `option`, `bridge`, `save`, `call` | (936, 28, 72, 23), (1018, 28, 59, 23), (1083, 28, 57, 23), (1142, 28, 54, 23) | inactive buttons |
| `eq_panel` | 8, 60, 1018, 398 | rounded panel, blue border |
| `plot` | 47, 69, 934, 155 | EQ graph canvas plot area |
| `ch_list_1`, `ch_list_10` | (987, 67, 33, 15), (987, 211, 33, 15) | overlay toggles, pitch 16 |
| `peq` | 11, 246, 36, 28 | inactive PEQ button |
| `num_1`, `num_31` | (48, 284, 29, 16), (978, 284, 29, 16) | table header cells |
| `q_1`, `gain_1`, `freq_1` | (48, 302, 29, 16), (48, 324, 29, 16), (48, 430, 29, 16) | editable cells (Freq row editable too) |
| `pass`, `rst` | (11, 353, 36, 23), (11, 385, 36, 23) | EQ bypass toggle, EQ reset |
| `slider_1`, `slider_31` | (54, 355, 16, 62), (985, 355, 16, 62) | band gain sliders |
| `hpf_panel`, `lpf_panel` | (1032, 59, 160, 196), (1032, 260, 160, 195) | filter panels |
| `hpf_type`, `hpf_freq_slider`, `hpf_freq_box`, `hpf_slope` | (1064, 110, 88, 18), (1048, 166, 62, 10), (1125, 163, 50, 16), (1064, 215, 88, 18) | (same offsets +201 y for `lpf_*`) |
| `hpf_type_prev`, `hpf_type_next` | (1043, 110, 14, 18), (1166, 110, 14, 18) | step arrows (also for slope and LPF) |
| `strip_panel` | 8, 462, 947, 233 | strip row panel |
| `main_label`, `main_fader`, `main_mute`, `main_box` | (32, 466, 32, 18), (35, 488, 20, 124), (40, 624, 16, 16), (22, 647, 48, 20) | Main column |
| `ch_btn_n` | 95 + 88(n−1), 470, 66, 23 | channel select buttons |
| `spk_n` | 95 + 88(n−1), 496, 66, 22 | speaker-type drop-down |
| `fader_n` | 119 + 88(n−1), 528, 20, 84 | channel fader (track + knob) |
| `mute_n`, `solo_n` | (105 + 88(n−1), 624, 16, 16), (138 + 88(n−1), 624, 16, 16) | mute icon, S button |
| `gain_n`, `phase_n` | (95 + 88(n−1), 647, 39, 20), (136 + 88(n−1), 647, 25, 20) | gain box, phase box |
| `link_n` | 98 + 88(n−1), 677, 14, 14 | link checkbox (+ channel name label to its right) |
| `link_label` | 16, 668, 55, 18 | "Link>>" (inert) |
| `car_panel` | 960, 462, 237, 233 | car panel |
| `unit_ms`, `unit_cm`, `unit_in` | (965, 471, 14, 14), (1048, 471, 14, 14), (1133, 471, 14, 14) | exclusive unit boxes |
| `car` | 1040, 520, 75, 150 | our car drawing (D3: different artwork, same box) |
| `marker_k`, `delay_k` (k = 1..10) | from `layout.json car.markers` | marker (click selects channel) and editable value |

Comparison only for the ids listed (each repeated id is compared for n = 1 and n = 10, all ten
for car markers). The deliberate-difference list (≤ 10 entries) is kept in `layout.json`:
D1 status text instead of window buttons, D2 logo artwork, D3 car artwork, D4 Freq row type (`freq_1`),
D5 H/L badge (`plot`); any further entry needs a reason. The limit of 10 is unchanged (5 used).

- **D4 Freq row:** the original clips the last cells ("10000".."20000" overflow the 29 px cell). Ours
  sets five-digit values in 8 px type (class `tight`) so every digit stays inside the cell.
- **D5 H/L badge:** the original prints a bare "H"/"L" just below the 0 dB line, where it lands on
  band numerals (e.g. over "24" near 4 kHz). Ours draws a small boxed yellow badge in the bottom strip
  of the plot with a faint dotted line up to the 0 dB line.

Beyond the rectangle check, `app/vm/visualdiff.py` scores our screenshots against the original's
baselines per region (mean absolute colour difference, ink position); the table is in the run's
`summary.md` and `fidelity-<baseline>/visual.md` (local-only). Known remaining visual differences
(not deliberate, not cheap): fader and slider knob artwork is flatter than the original's shaded
3-D caps, fader scale lacks the original's minor tick marks, checkboxes are smaller (14 px box
rectangle as measured), the original's graph labels use a larger font, gradient headers and the
hair-line dividers in the filter panels are not reproduced, car delay values show three decimals, inactive buttons keep the 60 % opacity look of this contract (the original shows them fully lit), and the connected baseline screenshot of the original has Pass active (big "EQ Pass" overlay), which inflates the graph region score.

## Graph rules (evolve the 001 graph)

- Frequency → x: `x = x0 + w · log10(f / 10.6) / log10(28500 / 10.6)`; gain → y:
  `y = y0 + h · (12 − g) / 24`, using the `plot` rectangle.
- Grid every 3 dB (labels "12dB" … "-12dB" left of the plot), 0 dB line yellow; vertical grid on
  the original's 1-2-5 steps; labels at 20, 50, 100, 200, 300, 500 Hz, 1, 2, 3, 5, 10, 20 kHz
  under the plot.
- Numerals at (band freq, band gain); selected numeral blue `#1997ff`; arrows `#3ddc84` at the
  band's −3 dB bandwidth ends `f · 2^(±1/(2·N))` where N = bandwidth in octaves from Q
  (`N = 2/ln2 · asinh(1/(2Q))`), clamped to at least 12 px from the numeral; caption
  `F:<f>Hz. G:<g>dB. Q:<q>` top-left; "H"/"L" letters at the HPF/LPF corner frequencies just
  below the 0 dB line (hidden when "OFF").
- Curves: selected channel and every overlay channel, each in `ch_colors[ch]`, 1.5 px; the 0 dB
  line is drawn in a different yellow and under the curves (fixes the 001 confusion).
- Pass overlay "EQ Pass" (large semi-transparent letters), curve dimmed.

## Interaction rules

| input | effect |
|---|---|
| click CH button `ch_btn_n` | select channel n for graph, table, sliders, filter panels, link row; no write |
| click numeral / table column / slider | select band; no write |
| drag numeral | gain (vertical) and frequency (horizontal), coalesced `eq:<ch>:<band>` |
| click arrow handle / wheel over plot | Q ×/÷ 1.1 per notch (arrow click ±0.1), clamped 0.4..20 |
| edit table cell + Enter or focus-out | clamp, write once; invalid text → revert, no write |
| drag slider | band gain, coalesced |
| Pass / RST | `eq.set_bypass` toggle / `eq.reset` then `channel.read` |
| filter type / slope drop-down or ◀ ▶ | one filter write with all three values |
| filter slider drag / box edit | coalesced `hpf:<ch>` / `lpf:<ch>`; box shows "OFF" at the end stop |
| speaker-type drop-down | `channel.set_speaker_type` |
| fader drag / gain box edit | coalesced `gain:<ch>` (−60..0) |
| mute icon / S / phase box | `channel.set_mute` / `channel.solo` / `channel.set_phase` |
| Main fader / box / mute | coalesced `master` (−60..+6) / `master.set_mute` |
| high / low source drop-down | `source.set_high` / `source.set_low`; low follows the amp |
| unit box | `delay.set_unit`; values re-rendered |
| click marker | select its channel's marker (blue) and its strip (same as CH button) |
| edit delay value + Enter | convert unit → ms, clamp 0..20.01, `channel.set_delay` (coalesced key, flushed at once) |
| link checkbox | research.md C10 |
| connection button | research.md C7 |
| Route, Option, Bridge, Save, Call, PEQ, "Link>>" | nothing (inactive look: 60 % opacity, default cursor) |
| any input while not connected | ignored |

Drop-downs open a short grey list below the control (like the original); Escape or a click
outside closes it.

## Look

Colours from research.md A7 (`layout.json colors`); system sans-serif 11–13 px for labels and
values, italic for the product name; panel corners rounded about 6 px; CH buttons light grey with
dark text, selected bright blue with white text; inactive buttons at 60 % opacity. Every icon is
our own inline SVG (research.md C16).

## Startup and lifecycle

1. Spawn the engine (`OCTAPRO_ENGINE` or the bundled resource), `engine.hello`, check
   `api_version == 1` (else status text "engine API mismatch" and stop).
2. Auto-connect with `OCTAPRO_TRANSPORT` (default `usb`; harness `hid`; development `fake`) and the
   selected device index; then C7 of research.md (subscribe, `master.read`, `channel.read_all`).
3. Metrics line `ready` (when `OCTAPRO_METRICS_FILE` is set) after the first fully populated draw;
   layout dump (when `OCTAPRO_LAYOUT_DUMP` is set) right after it.
4. Engine exit → button red, restart once, reconnect, re-read. Window close → `engine.shutdown`,
   wait ≤ 2 s, then kill.
