# UI reference: the original vendor app (words only)

Source: a scripted walk (`app/vm/ref/walk.json`, scenario `ref-original`) through the original
Windows app running under wine against the emulated amp in the local VM. The screenshots are
proprietary and stay in the git-ignored `app/vm/out/ui-reference/<run_id>/`; **this file has no
images and no copied text dumps**, only our own description and our own colour approximations.
Coordinates are given relative to the app window (1200 x 700 px; in the 1600 x 1000 capture the
window sits centred at offset 200, 150).

## 1. Overall structure

The app is a **single fixed-size window with no tabs and no navigation**. Everything is visible at
once, in four horizontal bands from top to bottom:

1. a **top bar** (about 60 px high),
2. the **EQ section**: a wide rounded panel on the left (about 1020 x 400 px) and, to its right,
   two narrow stacked panels for the **high-pass and low-pass filters** (about 160 x 200 px each),
3. a **channel strip row** (about 235 px high) with one column per output channel plus a main
   volume column on the left,
4. a **delay / car panel** at the right end of the channel strip row (about 240 px wide).

The window has its own frameless title area: three small round window buttons (minimise,
maximise, close) in the top-right corner. There is no menu bar; "Option" is a button with a
drop-down. The whole window uses a dark navy look: window background about `#002b56`, panel
headers about `#005695`, panel bodies about `#023d67`, data areas almost black (`#000c1a`),
selection highlight a bright blue (about `#1997ff`), connected state a muted teal-green (about
`#2d9279`), disconnected state a dark red (about `#791d1a`), disabled/neutral buttons mid grey
(`#747474`).

## 2. Top bar (left to right)

- Logo mark and the product name in a light italic script, with the model number after it.
- **Connection button** (about 127 x 26 px at x 210, y 25): shows the connection state. Red with
  the word for "disconnected" before connecting; one click starts the connection; it shows an
  intermediate "connecting" text, then turns green with the word for "connected". The app also
  shows a transient grey "uploading data" tips window during the initial full read; it stays on
  screen under the emulator until it is closed.
- **Device drop-down** next to it (the list holds one entry, the USB device).
- **Two source selectors**, each a round indicator plus label plus drop-down:
  "High source" (entries: Bluetooth, USB disk) and "Low source" (entries: High level, Low level,
  Optical, USB audio). The round indicator of the active tier is lit blue.
- Four text buttons in a row at the right: **Option**, **Bridge**, **Save**, **Call** (the last
  one opens the load dialog). Above them a pill-shaped **Route** toggle (turns bright blue when
  active) sits just below the window buttons.

## 3. EQ section

### 3.1 The graph (the part both prototypes must copy)

- The graph sits in the upper part of the EQ panel. Its plot area is about 933 px wide and only
  about 154 px high (it is **much flatter than a typical EQ plot**: roughly 6 : 1).
- **Vertical axis**: gain from +12 dB (top) to -12 dB (bottom); labels every 3 dB ("12dB", "9dB",
  ..., "0dB", ..., "-12dB") in small light-grey text in the left margin; horizontal grid lines at
  the same 3 dB steps; the 0 dB line is drawn in a warm yellow.
- **Horizontal axis**: logarithmic frequency. The 20 Hz mark is about 75 px *inside* the left
  edge and the 20 kHz mark about 42 px inside the right edge, so the visible range is roughly
  **10.6 Hz to 28.5 kHz** (about 272 px per decade). Labels under the axis at 20 Hz, 50 Hz, 100 Hz,
  200 Hz, 300 Hz, 500 Hz, 1 kHz, 2 kHz, 3 kHz, 5 kHz, 10 kHz and 20 kHz; vertical grid lines at
  those and at further 1-2-5 style steps (denser than a plain decade grid).
- **Band markers are the band numbers 1 to 31 drawn as white numerals**, not circles. Each numeral
  sits at the band's own frequency and at the band's own gain, so with gain 0 they all lie on the
  0 dB line and move vertically when the gain changes. Bands are spaced by frequency, so numerals
  crowd and overlap in the 600 Hz to 3 kHz region (for example 14/15/16 and 18/19).
- The **selected band** has its numeral drawn in bright blue, **two green arrow handles** (left and
  right of the numeral, pointing outward) and a **readout caption at the top-left of the plot**
  in the form "F:<freq>Hz. G:<gain>dB. Q:<q>". The arrow distance varies with Q: about 80 px each
  side at Q 1.0 and about 65 px at Q 4.3 (wider Q, closer handles). Two small letter markers
  ("H" and "L") are drawn near the bottom of the plot at the high-pass and low-pass corner
  frequencies of the channel.
- The **response curve** is a single thin line, coloured per channel (CH1 warm yellow, CH2
  green, CH3 teal, CH4 blue, CH5 purple, CH6 magenta, CH7 red, CH8 orange, CH9 and CH10 further
  distinct colours). It includes the filter slopes (the high-pass and low-pass corners are
  visible as roll-offs) and the band bumps.
- **Pass overlay**: with EQ pass active the word "EQ Pass" appears across the plot in very large,
  semi-transparent grey-blue letters; the curve is still drawn, in a pale yellow.
- **Channel list**: ten small stacked labels "CH1" to "CH10" along the right edge inside the
  graph panel; the active channel is a filled green label, other channels a dark label; clicking
  one switches the graph to that channel. (Selecting a channel with the strip buttons below
  switches the same graph.)

### 3.2 Below the graph

- A thin separator with a dark **PEQ** button at its left. Clicking it toggles into a "GEQ" mode
  in which the band table and sliders turn into a flat grey bar strip.
- A **data table with 31 columns**, one per band, with row labels at the left: "Num" (01..31), "Q"
  and "Gain". The selected band's Q cell is highlighted blue. The cells are editable.
- A row of **31 small vertical sliders** (gain per band, rounded grey knobs on a thin track),
  with two buttons at the left: **Pass** (EQ bypass toggle; lit blue when on) and **RST** (EQ
  reset). The selected band's knob is blue.
- A last row labelled "Freq" with each band's centre frequency (20.0, 25.0, 31.5, ... up to 20000;
  the right-hand cells are clipped because the text does not fit).

### 3.3 HPF / LPF panels (right of the EQ panel)

Two identical stacked panels titled "HPF:" and "LPF:". Each has, top to bottom: a **type**
drop-down with left/right step arrows (entries: Linkwitz-Riley as "Link", Bessel, Butterworth); a
**frequency** horizontal slider with a small numeric box showing the value or "OFF"; and a
**slope** drop-down with step arrows (6, 12, 18, 24, 30, 36, 42, 48 dB). Opening a drop-down shows
a short grey list under the control; the list closes with the Escape key.

## 4. Channel strip row

- **Main** column at the far left: the word "Main", a tall vertical fader with a scale from +6 to
  OFF (tick labels 6, 0, -20, -40, OFF on both sides), a speaker icon (main mute) and a small
  box with the value in dB.
- **Ten channel columns**, 88 px apart. Each column, top to bottom: a **channel button** "CH1" ..
  "CH10" (about 66 x 24 px; the active one is bright blue, the others grey); a **speaker-type
  drop-down** (entries HF, MF, LF, MHF, MLF, FF); a **vertical fader** with scale 0 / -20 / -40 /
  OFF on both sides; a **speaker icon** (channel mute; turns blue and crossed when muted) and an
  **S** button (solo); two small boxes side by side: the **delay value** and the **phase** toggle
  (shows 0 or 180 degrees, blue when 180); and, at the very bottom, a **link checkbox** with the
  channel name. A "Link>>" label at the left of that checkbox row opens/closes the link selection
  (it was clicked in the walk; no extra panel appeared).

## 5. Delay / car panel (right end of the strip row)

Three unit checkboxes at the top (MS, CM, IN = milliseconds, centimetres, inches); selecting one
changes the number format of the eight delay values (3 decimals for ms, 2 for the others). Below
them a **car outline** with eight round markers around it (one per speaker position), each with a
numeric delay value next to it; the active marker is blue.

## 6. Routing matrix (the "Route" toggle)

Clicking Route **replaces the whole EQ section** with a matrix: 14 columns (six high-level inputs
IN-1..IN-6, Bluetooth L/R, USB-disk L/R, optical L/R, USB L/R) by 10 rows (outputs CH1..CH10);
every cell is an editable number (0 to 100, orange for the left-hand input of a pair and blue for
the right-hand one), the selected cell highlighted. Arrows point down into the column headers and
right out of the rows. A small **RST** button sits at the top-right. Clicking Route again returns
to the EQ section. The strip row below stays visible.

## 7. Option menu and dialogs

- **Option** opens a grey vertical menu with six entries: Language (with a sub-menu: English and
  Ukrainian), Factory reset, Sensitivity, Noise-gate threshold, Firmware version, Software version.
- All dialogs are **small grey modal panels with a dark-blue title bar and a white close "x"
  button** at the top right, centred over the EQ section; they block the main window until closed
  (they do not close with the Escape key; the close button or Cancel is needed).
  - *Factory reset*: warning text and **OK / Cancel** buttons.
  - *Sensitivity*: three checkbox rows (6 V, 20 V, 36 V); the first one is checked.
  - *Noise gate*: a short instruction, an ON/OFF box, a numeric field (the current threshold),
    and **Get / Set** buttons.
  - *Firmware version* and *Software version*: a single line of text in a grey box.
  - *Bridge*: explanation that bridging clears existing links, one checkbox "CH7 bridges with CH8"
    and **OK / Cancel**.
  - *Save*: six preset buttons M1..M6 (the stored one highlighted blue) and an **Export** button
    for a computer file; *Load* ("Call"): the same six buttons and an **Import** button.
  - Export/Import open the platform's native file dialog (file name field, a file-type filter for
    the preset format, Open/Cancel).

## 8. Interaction hints seen while walking

- Clicking a band numeral selects it; the highlighted table column and slider follow.
- Click-and-keyboard behaviour for numeric cells was not exercised (focus handling under the
  emulation is unreliable); the table cells show a text cursor when focused.
- Hovering a menu entry highlights it bright blue; menus and drop-down lists are non-modal until
  an entry is chosen.
- A modal dialog dims nothing; it is simply drawn on top.

## 9. Differences between the original and the prototype contract

The prototypes implement **only the EQ graph screen**, scaled to a 1280 x 800 window. The list of
deliberate differences is in [contracts/eq-graph-ui.md](./contracts/eq-graph-ui.md) under
"Changes from the UI reference".
