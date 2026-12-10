# Contract: EQ-graph prototype UI (shared by prototype A and B)

Both prototypes MUST implement exactly this geometry, behaviour and look so the VM harness can
drive them with the same pixel coordinates and the decision report compares like with like.
The numbers live in `app/shared/layout.json` (single source); this file explains them.

**Origin of the numbers**: the values below are the initial plan. Before any prototype is built,
the original-app UI reference (`ui-reference.md`, research.md C16) is captured and analysed, and
the region order, proportions and EQ-graph details here and in `layout.json` are updated to
follow it (scaled to the 1280×800 prototype window). The update is recorded in a "Changes from
the UI reference" list at the end of this file. Behaviour rules below stay as written unless the
reference shows the original behaves differently; any such difference is noted there too.

## Window and regions (logical pixels, scale factor 1, default window 1280×800, not resizable
in the prototype)

| region | x | y | w | h | content |
|---|---|---|---|---|---|
| top bar | 0 | 0 | 1280 | 48 | app title (left), connection badge |
| badge | 1100 | 10 | 160 | 28 | text `Connected` on green `#2fbf4a` / `Disconnect` on red `#d03a2f`, white text |
| channel selector | 16 | 60 | 1248 | 32 | 10 toggle buttons `CH1`…`CH10`, each 112×32 with 12 px gap starting x=16; selected = green border + green text |
| graph | 16 | 104 | 1248 | 480 | EQ graph (below) |
| readout | 16 | 600 | 1248 | 48 | band selector: `◀` button (x=24, 32×32), band-number field `NN` (x=60, 48×32), `▶` button (x=112, 32×32) — selects any band 1–31 even when points overlap; editable fields `Freq (Hz)`, `Gain (dB)`, `Q` at x = 200, 440, 680 (field 160×32, y=608) |
| status line | 16 | 760 | 1248 | 24 | engine/api version, last error (small grey text) |

## Graph mapping

- Plot area inside the graph region: left margin 48 (dB labels), bottom margin 28 (Hz labels),
  top 8, right 8 → plot rect `x0=64, y0=112, w=1192, h=444`.
- Frequency → x: `x = x0 + w * log10(f/20) / log10(20000/20)` (20 Hz at left edge, 20 kHz at
  right edge; values up to 20.6 kHz clamp to the right edge).
- Gain → y: `y = y0 + h * (12 - g) / 24` (+12 dB top, −12 dB bottom; 0 dB at the middle).
- Grid: vertical lines at 20, 50, 100, 200, 500, 1k, 2k, 5k, 10k, 20k Hz (labels
  `20 50 100 200 500 1k 2k 5k 10k 20k`), lighter lines at the other 1-2-5 decade steps omitted;
  horizontal lines every 3 dB, labels every 6 dB.
- Curve: sum of the 31 peaking bands plus HPF and LPF magnitude (read-only), evaluated at
  ≥ 400 log-spaced points across the plot width, 2 px green `#3ddc84` line.
- Band points: circles of radius 6 px at `(x(freq), y(gain))` — **gain of the band itself, not of
  the summed curve**, so positions are predictable; unselected fill `#9aa0a6`, selected fill
  `#3ddc84` with a 2 px white ring; the band number is drawn above the selected point.
- Q handles (like the original's green arrows): two small triangles 14 px left and right of the
  selected point; clicking the right one increases Q by 0.1 (narrower), the left one decreases.
- EQ bypass overlay: when bypass is on, the text `EQ PASS` centred in the plot, curve drawn dim.

## Interaction

| input | effect |
|---|---|
| mouse down on a point (hit radius 10 px; topmost = highest band number wins ties) | select band, start drag |
| drag vertical | gain from y (clamped −12..+12, snapped to 0.1 dB) |
| drag horizontal | freq from x (clamped 20..20600, rounded to 1 Hz) |
| mouse wheel over the selected point or anywhere in the plot while a band is selected | Q × 1.1 per notch up / ÷ 1.1 per notch down, clamped 0.4..20, snapped to 0.1 |
| click a point without moving | select only, no write |
| click `◀`/`▶` or type a band number in the readout | select the previous/next/typed band (wraps 31→1), no write |
| type in readout field + Enter (or focus out) | clamp to range, write, update graph |
| arrow keys with a band selected | Up/Down gain ±0.1 dB, Left/Right freq ×/÷ 1/24-octave, PgUp/PgDn Q ±0.1 |
| click `CHn` | `channel.read` for n, redraw with its bands; selection cleared |

While dragging, the curve and point redraw on every pointer event (target ≥ 30 fps); writes go
through the engine-client coalescing writer (≤ 1 send per 33 ms per (ch, band), final value
flushed on mouse up). After a write reply, the UI adopts `applied` values (quantised).

## Look

Background `#1e2124`, panels `#2a2e33`, grid lines `#3a3f45`, labels `#b0b6bc`, accent green
`#3ddc84`, font: system sans-serif 12/14 px. These colours are our own choice inspired by the
original's dark-charcoal/green style; no colours, images or style sheets are extracted from vendor
files.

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
