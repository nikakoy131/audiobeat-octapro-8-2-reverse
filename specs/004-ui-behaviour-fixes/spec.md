# Feature 004: UI behaviour fixes (match the original vendor app)

Status: implementing. Branch `004-ui-behaviour-fixes` (from master 2cce368).

## Problem

The owner found that our app behaves differently from the original vendor app in six areas.
`research.md` holds the observed behaviour (measured with the original app under wine against the
emulator; packets copied from the emulator log).

## Requirements

- **FR-001 Dropdowns.** The popup opens directly below the combo, same width as the combo, 24 px
  rows, opaque `#757575` fill, `#aeaeae` + `#0451d1` double border, white text, hover-only highlight
  `#00a3f7`; it covers everything below it. A hovered closed combo is `#363636` with a `#00a3f7`
  border. Keyboard: Up/Down on a focused closed combo change the value and write at once (no wrap);
  with the list open Up/Down/Home/End/PageDown move an invisible current item, Return picks it,
  Escape cancels.
- **FR-002 Keyboard and wheel.** Pressing a fader, slider or EQ band slider focuses its value box
  (solid `#00a3f7`, text selected, handle blue). Up/Down step 0.1 in the box unit (delay: one
  sample, 1/48 ms) and write at once; Left/Right never change a value (EQ row: previous/next band);
  the wheel steps 0.1; a click on a fader track steps 0.1 toward the click; a CH button click resets
  the selected band to 1 and focuses band 1's Q cell; Enter keeps focus.
- **FR-003 Filter OFF.** HPF OFF = 19.6 Hz, LPF OFF = 20600 Hz, shown only at exactly those values;
  sliders are linear 19.6..20600 Hz; HPF and LPF clamp against each other (an HPF pushed into the LPF
  re-sends the LPF). Builders accept 19.6..20600.
- **FR-004 Phase / gain box.** One 66 x 22 block, shared border `#646567`; gain `#00345a`, phase 0
  `#1f1f1f`, 180 `#1997ff` with `#00a3f7` border; the text fits.
- **FR-005** Faders are selectable and adjustable by the arrows (FR-002).
- **FR-006 Links.** Group semantics of the original (see research.md section 5): leader entry,
  dissolve rules, EQ-pass copy only when different, gain mirrored as a delta, EQ bands and HPF/LPF
  mirrored in the UI only, mute/phase/delay not mirrored, speaker combos locked, member CH buttons
  styled. New CMD 0x2c (all ten channel gains) with builder, tests, PROTOCOL.md, emulator support and
  the additive engine method `channel.set_gains` (api_version stays 1).
- **FR-007 Other findings.** EQ Q max 15, EQ frequency minimum 19.7 Hz and two typed decimals, plot
  keys (Left/Right = band, PageUp/PageDown nothing, wheel nothing), editing a car delay box does not
  select its channel.

- **FR-008 Crossover curve.** The EQ graph draws HPF/LPF exactly as the original does (research.md section 7):
  one biquad at a fixed corner, Q by type (Link 0.64, Bessel 0.72, Butterworth 0.67), dB scaled by
  slope/12, the original's frequency stretch on a 512-point 10.6 Hz..28.5 kHz grid, OFF drawn flat
  (HPF <= 19.7 Hz, LPF >= 20600 Hz). It is the original's DRAWING model, not the amp's DSP response.
- **FR-009 Speaker type.** After the speaker-type packet (the only packet) the UI shows the table
  frequencies (HF 2200/OFF, MF 300/2200, LF OFF/300, MHF 600/OFF, MLF OFF/1600, FF OFF/OFF) and keeps the
  channel's slope and type; the next filter edit sends the table value. Whether the amp itself applies the
  table is unverified without hardware.
- **FR-010 Route matrix keys.** Click focuses a cell (`#616161`, text selected); Up/Down step 1 (0..100,
  re-sent at the limits, whole row); the wheel steps the hovered cell; Return/focus-out write the typed value
  (even unchanged; decimals rounded, over 100 clamped) and Return keeps the focus; Tab/Shift+Tab walk the
  cells row-major with wrap; Left/Right/PageUp/PageDown/Home/End do nothing.

## Deliberate differences (recorded in `app/shared/layout.json`)

- Invalid typed text reverts and writes nothing (the original writes 0 or the minimum).
- Typed "OFF" and units ("Hz") are understood by the filter boxes (the original uses atof).
- A box that loses focus does not re-send its unchanged value (route cells do re-send, as the original).
- Invalid text in a route cell reverts and writes nothing (the original writes 0); Escape reverts.
- Slider values are rounded to 0.1 Hz only in the display, not on the wire (same as the original).

## Out of scope

Hardware verification (the amp is not connected); CMD 0x2c device-side effect is recorded as
unverified.
