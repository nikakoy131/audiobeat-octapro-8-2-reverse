# Research: observed behaviour of the original app (feature 004)

Source: the original vendor app (V1.0.7) under wine on Xvfb in the VM, against the stateful
emulator (`scripts/uhid_shim.py`); inputs by xdotool, packets read from the emulator log. No
screenshots are committed. Window coordinates = screen minus the window origin (200,150). Bytes
after a command's checksum are stale buffer leftovers. Wine drew a serif fallback font in that run;
sizes and positions are valid, the font family is not. Without a window manager the focus follows
the pointer, so every keyboard result was confirmed by the packet it produced.

To reproduce: `app/vm/scenarios/ref-original.sh` (see PROTOCOL.md "Differential check").

## 1. Dropdown popups

- Separate top-level window, same width as the combo's text area (the step arrows excluded), top edge
  1 px under the combo's bottom border, rows 24 px, height rows x 24 + 4, no scrollbar. Examples:
  HPF/LPF Type 90x76 (3 rows), Slope 90x196 (8), speaker type 66x148 (6), Low Source 128x100 (4),
  High Source 88x52 (2).
- Opaque: it hides what is below it (Type list hides the freq box; Slope list hides the LPF panel).
- Colours: outer border 1 px `#aeaeae`, inner 1 px `#0451d1`, fill `#757575`, white text with about
  6 px left padding. Hover row `#00a3f7` over the full inner width. The current value is NOT
  highlighted on opening; with the mouse outside the list no row is highlighted.
- Closed combo: fill `#07244b`, 1 px `#0f0d0e` border; hovered: fill `#363636`, border `#00a3f7`.
  Keyboard focus has no visible style.
- Closed + focused: Up/Down select previous/next and send at once (Slope 36 -> 42 -> 36 sent
  `e0 a2 0a 00 b7 01 05 00 00 7a 45 06 00 62` then `... 05 00 61`). Left, Right, Home, End, Space,
  F4, Alt+Down do nothing.
- Open: Up/Down/Home/PageDown move an invisible current item; Return picks it and sends (Down Down
  from 24 dB + Return -> 36 dB; Home + Return -> 6 dB; PageDown + Return -> 48 dB); Escape closes
  without change; Return without moving sends nothing.
- Speaker-type combos of linked channels do not open. The step arrows stop at the ends (no wrap, no
  packet).

## 2. Keyboard and wheel

Every value control is a slider plus a value box. Clicking a slider, fader or EQ band slider moves
keyboard focus to its value box: drawn focused (solid `#00a3f7`, text selected `#3096fa`), handle
blue. Up/Down change the value by 0.1 of the box unit and send at once; PageUp/PageDown, Home, End do
nothing; Left/Right do not change values.

| control | Up/Down | Left/Right | wheel |
|---|---|---|---|
| CH fader handle | 0.1 dB, `08 .. b7 0n 03 <f32>` | focus moves | 0.1 dB per notch |
| fader track click | steps 0.1 dB toward the click (CH5 -4.0 -> -4.1 -> -4.2) | | |
| Main fader | 0.1 dB (Up at +6 re-sends 6.0) | focus moves | about 0.1 |
| EQ band slider / Gain cell | gain 0.1 dB (`0a .. 01 0a`) | previous / next band (no packet) | gain 0.1 |
| EQ Q cell | Q 0.1 | band navigation | |
| EQ Freq cell | 0.1 Hz | band navigation | |
| EQ plot numeral | gain 0.1 dB | band navigation | wheel over the plot sends nothing |
| HPF/LPF slider | freq 0.1 Hz | focus moves | 0.1 Hz |
| Delay box | one sample = 0.02083 ms (cm: 0.71) | | one sample when focused |
| CH n button | focus goes to EQ band 1's Q cell, selected band resets to 1 | | |

When focus leaves a box it commits again (re-sends its current value). Typed text is not validated:
parsed like `atof`, clamped; invalid text becomes 0 (gain "ab" -> 0.0 dB sent; EQ Q "ab" -> 0.4;
EQ freq "abc" -> 19.7; HPF/LPF "OFF" or "abc" -> the minimum). Gain "-80" -> -60.0, "12" -> 0.0.
The manual (EN p.12) confirms wheel and Up/Down for the precise delay.

## 3. HPF/LPF frequency OFF

- HPF OFF = 19.6 Hz (`e0 a2 0a 00 b7 01 05 cd cc 9c 41 ..`); "OFF" only at exactly 19.6; 19.7 shows
  "19.7Hz"; 20.0 shows "20.0Hz". LPF OFF = 20600 (`.. 01 06 00 f0 a0 46 ..`); 20599 shows
  "20599.0Hz". LPF minimum is 19.6 Hz and is not shown as OFF.
- Typing (HPF = 3999.9, LPF = OFF before each try): LPF "OFF"/"abc"/"1000"/"1k"/"10" -> 3999.9 (the
  HPF value: LPF is clamped to at least HPF); "25000" -> 20600; "12345.67" -> 12345.67. HPF "20" ->
  20.0; "10"/"OFF" -> 19.6 (OFF); HPF "15000" with LPF = 12345.67 -> HPF clamped to 12345.7 and the app
  also re-sends the LPF: `... 01 05 cd e6 40 46 07 00 dd` then `... 01 06 cd e6 40 46 03 01 db`.
- The slider is LINEAR in Hz from 19.6 to 20600 (groove about 61 px, one pixel about 337 Hz; at or left
  of the start = OFF). Values are not rounded. Dragging HPF past LPF stops at the LPF value and
  re-sends the LPF; dragging LPF below HPF stops at the HPF value.
- The arrows and dropdowns keep the frequency (one packet with freq, slope and type).
- EQ band: freq minimum 19.7 Hz (typing "10" sent `9a 99 9d 41`), Q maximum 15.0 (typing "30" sent
  byte 0x96), Q minimum 0.4, gain +-12; typed decimals are kept (1234.56).

## 4. Phase box and gain box

Gain box and phase box are one 66 x 22 block (CH1: y 646..667, gain x 95..135, phase 136..160 with
a 2 px shared border `#646567`). Gain box: fill `#00345a`, light grey centred text. Phase 0: fill
`#1f1f1f`; phase 180: border `#00a3f7`, fill `#1997ff`, white text of 9-10 px that fits with 1 px to
spare. A focused gain box is solid `#00a3f7`; selection fill `#3096fa`. The selected channel is shown
only by the CH button; clicking a fader does not select its channel.

## 5. Channel links

Group table = CMD 0x1c sub 0x21, 12 u16 at [7:31]. The mask goes into the entry of the channel that
was SELECTED when the group was last edited (the leader); the other entries hold only their own bit.

| step | result |
|---|---|
| CH1 selected, tick CH2 | EQ-pass copy `05 .. 02 07 01 a1` (only if it differs), then entry1 = 0x0003 |
| tick CH3 | pass copy, entry1 = 0x0007 |
| untick a member | identity table when only two remain, else the mask without it |
| untick the selected channel's own box | whole group dissolved (identity table) |
| group {1,2}, select CH4, tick CH5 | entry1 = 0x0003 kept, entry4 = 0x0018 |
| then tick CH1 (CH4 selected) | entry1 = 0x0001, entry4 = 0x0019: CH2 is unlinked, the old group dissolved |
| group {1,2} led by CH1, select CH2, tick CH3 | entry1 = 0x0001, entry2 = 0x0007 |
| (CH2 selected) untick CH1 | entry2 = 0x0006 |

The link row shows only the selected channel's group. Members of the selected channel's group get a
light-blue CH button with an orange border and dark text.

Edits on a linked channel: gain/fader sends `08 .. 03 <f32>` for the edited channel plus the new bulk
packet (below), and the other members are mirrored as a delta (CH1 -6.9 -> -10.0 moved CH2 -3.3 ->
-6.4); mute, phase, delay are neither sent nor mirrored; speaker-type combos of linked channels do not
open; EQ band edits and HPF freq/slope are mirrored in the UI with one packet for the edited channel.

**CMD 0x2c, all ten channel gains**, sent only while links exist, after a linked gain change (also
during a drag):

```
e0 a2 2c 00 b7 00 c0 | 10 x float32 LE = CH1..CH10 gain dB at [7:47] | checksum [47]
e0 a2 2c 00 b7 00 c0 00 00 20 c1 cc cc cc c0 fa ff 9f c0 00 00 a0 c0 04 00 80 c0 04 00 80 c0
   00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 9c
   = [-10.0, -6.4, -5.0, -5.0, -4.0, -4.0, 0, 0, 0, 0]; (sum(pkt[4:47]) - 0x20) & 0xff = 0x9c
```

## 6. Other findings

CMD 0x2c is new. HPF OFF 19.6 and linear sliders contradict spec 002 C11. Q max 15; the original
plot ignores the wheel and PageUp/PageDown and walks bands with Left/Right. Editing a car delay box
does not select that channel. Delay in cm is quantised to 48 kHz samples. The speaker-type lock on
linked channels and the dropdown colours are not in the 002 contract.
