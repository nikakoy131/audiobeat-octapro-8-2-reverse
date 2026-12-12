# Contract: EQ-graph prototype UI (shared by prototype A and B)

> **Historical (superseded by features 002 and 003).** This document describes the foundation
> prototype. The Slint prototype and the crates and web files built only for it (`crates/eq-math`,
> `proto-slint`, `shell-connect`, `eq-web`, `metrics-web`, `src/eq-graph.ts`) were removed or
> replaced; the current window, engine methods and dialogs are specified in
> `specs/002-main-mixer-screen/` and `specs/003-app-dialogs/`. Read it as decision history.

Both prototypes MUST implement exactly this geometry, behaviour and look so the VM harness can
drive them with the same pixel coordinates and the decision report compares like with like.
The numbers live in `app/shared/layout.json` (single source); this file explains them.

**Origin of the numbers**: the values below were updated from the UI reference (task T028); they were originally an initial plan. Before any prototype is built,
the original-app UI reference (`ui-reference.md`, research.md C16) is captured and analysed, and
the region order, proportions and EQ-graph details here and in `layout.json` are updated to
follow it (scaled to the 1280×800 prototype window). The update is recorded in a "Changes from
the UI reference" list at the end of this file. Behaviour rules below stay as written unless the
reference shows the original behaves differently; any such difference is noted there too.

## Window and regions (logical pixels, scale factor 1, default window 1280×800, not resizable
in the prototype)

The layout is the original app's window (1200×700) scaled by 1280/1200 = 1.0667 in both
directions (so it occupies 1280×747) plus a status line at the bottom. Only the EQ graph screen
is built; the parts of the original that are not part of it (filter panels, faders, delay/car
panel) are left as empty dark panels. All numbers are in `app/shared/layout.json`.

| region | x | y | w | h | content |
|---|---|---|---|---|---|
| top bar | 0 | 0 | 1280 | 64 | app title (left), connection badge |
| badge | 224 | 27 | 135 | 28 | text `Connected` on teal-green `#2d9279` / `Disconnect` on dark red `#791d1a`, white text (as in the original: left of centre in the top bar) |
| graph panel | 8 | 64 | 1086 | 427 | EQ graph (plot rect below) with the readout under it |
| readout | 16 | 312 | 1060 | 48 | band selector: `◀` button (x=24, y=320, 32×32), band-number field `NN` (x=60, 48×32), `▶` button (x=112, 32×32) — selects any band 1–31 even when numerals overlap; editable fields `Freq (Hz)`, `Gain (dB)`, `Q` at x = 200, 440, 680 (field 160×32, y=320) |
| channel row | 101 | 501 | 916 | 26 | 10 toggle buttons `CH1`…`CH10`, each 70×26 with a 24 px gap (pitch 94), like the original's strip buttons; selected = bright blue fill |
| status line | 16 | 760 | 1248 | 24 | engine/api version, last error (small grey text) |

## Graph mapping

- Plot rect (inside the graph panel): `x0=50, y0=74, w=995, h=164` — flat, about 6 : 1, like the
  original.
- Frequency → x: `x = x0 + w * log10(f/10.6) / log10(28500/10.6)`. The visible axis runs from
  about 10.6 Hz to 28.5 kHz (the original's range), so 20 Hz is 80 px inside the left edge and
  20 kHz 45 px inside the right edge; about 290 px per decade. Parameter values are still
  clamped to 20..20600 Hz.
- Gain → y: `y = y0 + h * (12 - g) / 24` (+12 dB top, −12 dB bottom; 0 dB in the middle, drawn as
  a warm yellow line).
- Grid: vertical lines at 20, 50, 100, 200, 300, 500, 1k, 2k, 3k, 5k, 10k, 20k Hz (labels
  `20 50 100 200 300 500 1k 2k 3k 5k 10k 20k`); horizontal lines and labels every 3 dB
  (`12dB 9dB … −12dB`).
- Curve: sum of the 31 peaking bands plus HPF and LPF magnitude (read-only), evaluated at
  ≥ 400 log-spaced points across the plot width, 1.5 px line (warm yellow `#d8c050`).
- Band markers: the band **number as a white numeral** drawn centred at `(x(freq), y(gain))`
  (the band's own gain, not the summed curve, so positions are predictable); the selected band's
  numeral is bright blue `#1997ff`. Hit radius 10 px around the numeral centre.
- Q handles: two small green `#3ddc84` triangles pointing outward, 14 px left and right of the
  selected numeral; clicking the right one increases Q by 0.1 (narrower), the left one decreases.
- A caption `F:<freq>Hz. G:<gain>dB. Q:<q>` is drawn at the top-left of the plot for the selected
  band.
- EQ bypass overlay: when bypass is on, the words `EQ Pass` large and semi-transparent across the
  plot, curve drawn dim.

## Interaction

| input | effect |
|---|---|
| mouse down on a band numeral (hit radius 10 px; topmost = highest band number wins ties) | select band, start drag |
| drag vertical | gain from y (clamped −12..+12, snapped to 0.1 dB) |
| drag horizontal | freq from x (clamped 20..20600, rounded to 1 Hz) |
| mouse wheel over the selected point or anywhere in the plot while a band is selected | Q × 1.1 per notch up / ÷ 1.1 per notch down, clamped 0.4..20, snapped to 0.1 |
| click a point without moving | select only, no write |
| click `◀`/`▶` or type a band number in the readout | select the previous/next/typed band (wraps 31→1), no write |
| type in readout field + Enter (or focus out) | clamp to range, write, update graph |
| arrow keys with a band selected | Up/Down gain ±0.1 dB, Left/Right freq ×/÷ 1/24-octave, PgUp/PgDn Q ±0.1 |
| click `CHn` in the channel row | `channel.read` for n, redraw with its bands; selection cleared |

While dragging, the curve and point redraw on every pointer event (target ≥ 30 fps); writes go
through the engine-client coalescing writer (≤ 1 send per 33 ms per (ch, band), final value
flushed on mouse up). After a write reply, the UI adopts `applied` values (quantised).

## Look

Window background `#002b56`, panel `#023d67`, panel header `#005695`, data area `#000c1a`, grid
`#2a4a6a`, labels `#9eaab4`, selection/accent `#1997ff`, Q handles `#3ddc84`; font: system
sans-serif 12/14 px. The colours are our own approximations of the dark-navy original; no
colours, images or style sheets are extracted from vendor files.

## Startup and lifecycle

1. Spawn the engine (path from `OCTAPRO_ENGINE` or the bundled location), `engine.hello`, check
   `api_version == 1` (else show "engine API mismatch" in the status line and stop).
2. `device.connect` with transport from `OCTAPRO_TRANSPORT` (default `usb`; harness uses `hid`;
   dev may use `fake`).
3. `events.subscribe {topics:["knob","connection"]}`; `channel.read {ch:1}`; draw; write the
   `ready` metrics line (research.md C11).
4. On `event.connection` disconnected → badge `Disconnect`; on engine exit → badge `Disconnect`,
   restart engine once, then reconnect and re-read the selected channel (no replay of writes).
5. On window close → `engine.shutdown`, wait ≤ 2 s, then kill.

## Changes from the UI reference

Derived from [../ui-reference.md](../ui-reference.md); the interaction rules above are unchanged
because the reference does not contradict them.

1. **Scale**: original 1200×700 window → ×1.0667 (1280 wide), plus a 53 px status line; the
   original's window is frameless with its own buttons, the prototype keeps the OS title bar.
2. **Frequency axis**: 10.6 Hz .. 28.5 kHz (was 20 Hz .. 20 kHz edge to edge), with 300 Hz, 3 kHz
   labels added.
3. **Plot aspect**: 995×164 (was 1192×444); much flatter, as in the original.
4. **Markers**: numerals instead of circles; no white ring on the selected one (it turns blue).
5. **Channel selector**: moved from under the top bar to the strip row position of the original,
   70×26 buttons at pitch 94; the original's second list (CH1..CH10 at the right edge of the
   graph) is not built.
6. **Badge**: moved to the original's position (left of centre of the top bar); colours changed to
   the original's muted teal/dark red.
7. **Q handles**: fixed 14 px offset; the original draws them at the band's bandwidth ends (about
   80 px at Q 1, 65 px at Q 4.3). Kept simple for the prototype.
8. **Readout**: a single-band readout with band selector instead of the original's 31-column Num/Q/
   Gain table, 31 gain sliders and Freq row below the graph (not built).
9. **Not built** (left as empty panels): HPF/LPF panels (their effect on the curve is drawn), strip
   faders, mute/solo/phase/delay boxes, delay/car panel, routing matrix, Option/Bridge/Save/Call,
   source selectors, PEQ/GEQ switch, RST.

