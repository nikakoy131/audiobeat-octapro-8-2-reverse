# Contract: dialogs, menus and the route matrix (geometry, behaviour, look)

The numbers live in `app/shared/layout.json` (version 3, single source; data-model.md "Layout
entities"); this file explains them. Coordinates are window-relative in the 1200 × 700 window
(research.md A7, re-measured by T005; dialog element rects below are the reference rects).
Tolerance 4 px unless stated.

## Common frame (every dialog)

- Frame `dlg_<kind>` at the reference rect; title bar 37 px high, dark blue, title text 14 px
  light grey at +24 px from the left; close button `dlg_<kind>_close` 20 × 20 at the title bar's
  right end (light square with a dark "×", our own SVG); body mid grey; body text light grey 13 px.
- A transparent blocker covers the whole window under the frame: clicks outside the frame do
  nothing; Escape does nothing (as the original). The frame closes on ×, Cancel or a completed
  action.
- Buttons: dark rectangles with light text; highlighted/selected bright blue `#1997ff`; disabled
  60 % opacity with default cursor.
- Every action that needs the amp is ignored while disconnected and the body shows "Not
  connected" in a status line at the bottom of the body.

## Elements (reference rects, x, y, w, h)

| baseline | id | rect | behaviour |
|---|---|---|---|
| `route` | `route` (pill, lit) | 958, 2, 124, 21 | toggles `view` |
| `route` | `route_panel` | 8, 57, 1184, 401 | matrix panel, replaces `eq_panel`, `hpf_panel`, `lpf_panel` |
| `route` | `rt_hdr_1` / `rt_hdr_14` | 17, 92, 77, 16 / 1031, 92, 77, 16 | column labels under down-arrows (pitch 78) |
| `route` | `rt_cell_1_1` / `rt_cell_10_14` | 17, 113, 77, 33 / 1031, 419, 77, 33 | cells (row pitch 34); odd columns orange `#f08a3c`-ish, even blue `#3aa0ff`-ish |
| `route` | `rt_row_1` / `rt_row_10` | 1118, 120, 52, 18 / 1118, 426, 52, 18 | "→ CHn" labels |
| `route` | `rt_rst` | 1118, 84, 36, 23 | matrix RST: drawn inactive and inert (research C4; deliberate difference `rt_rst`) |
| `option_menu` | `option` (lit) | 936, 28, 72, 23 | opens/closes the menu |
| `option_menu` | `opt_menu` | 936, 53, 178, 132 | entries `opt_item_1..6` 22 px high: Language ▸, Factory Reset (disabled), Sensitivity, Noise gate threshold, Firmware Version, Software Version |
| `language` | `opt_lang_menu` | 1112, 54, 126, 44 in the original; ours is at x=810 (opens to the left, deliberate difference `opt_lang_menu`) | `opt_lang_1` English (active, tick), `opt_lang_2` Ukrainian (disabled) |
| `sensitivity` | `dlg_sensitivity` | 450, 220, 280, 180 | `sens_box_1..3` (506, 258/308/358, 14, 14) exclusive; labels "Sensitivity 6V/20V/36V" |
| `noise_gate` | `dlg_noise_gate` | 433, 220, 315, 180 | caution line; `ng_onoff` 612, 307, 43, 17 (ON/OFF); `ng_field` 465, 340, 101, 25; `ng_get` 577, 340, 63, 25; `ng_set` 652, 340, 73, 25 |
| `fw_version` | `dlg_fw_version` | 412, 220, 357, 180 | `fw_text` centred firmware text (not clipped in ours: D7) |
| `sw_version` | `dlg_sw_version` | 433, 220, 315, 180 | `sw_text` "<app> (engine <engine>)" (D6) |
| `bridge` | `dlg_bridge` | 284, 194, 613, 232 | warning line; `br_box` 529, 300, 19, 19 + label "CH7 Bridges with CH8"; `br_ok` 484, 362, 61, 19; `br_cancel` 635, 362, 61, 19 |
| `save` | `dlg_save` | 411, 195, 359, 232 | label "Save as built-in sound effects:"; `ps_m1..m6` (437/545/652, 273/310, 89, 27); label "Save as a computer file:"; `ps_export` 641, 367, 97, 35 (rounded) |
| `load` | `dlg_load` | 411, 195, 359, 232 | same with "Load built-in sound:", "Load the computer file:", `ps_import` |
| `eq_reset` | `dlg_eq_reset`, `rst_current`, `rst_all`, `rst_cancel` | measured (layout.json): `dlg_eq_reset` 433, 213, 315, 194; `rst_all` 461, 343, 84, 26; `rst_current` 548, 343, 84, 26; `rst_cancel` 635, 343, 84, 26 | reset choice |

Factory reset dialog: not built. System file dialogs: not compared.

## Interaction rules

| input | effect |
|---|---|
| Route pill | toggle EQ view ↔ matrix view; strips/car unaffected |
| click matrix cell | select it, open for typing with the value selected; Enter / click elsewhere confirms (clamp 0..100, invalid → revert), Escape reverts; confirm → `routing.set` with the column's crosspoint name for the current low source |
| low source changes | IN-1..IN-6 re-render from the matching bank |
| matrix RST | per research C4 |
| Option | open menu (button lit); hover highlights; Language hover/click opens the sub-menu; Escape / outside click closes; disabled entries do nothing and keep the menu open |
| Sensitivity entry | open `sensitivity`; box click → only that box ticked → `sensitivity.set` |
| Noise gate entry | open `noise_gate` (field = last `noise_gate_db`, ON/OFF = session); Get → `noise_gate.measure` → field; Set → parse/clamp −100..0 → `noise_gate.set_threshold`; ON/OFF → `noise_gate.set_enabled` |
| Firmware / Software Version entry | open the text dialog |
| Bridge | open `bridge` with `br_box` = session; OK: changed → `bridge.set`, links cleared, close; unchanged → close; Cancel/× → close, nothing sent |
| Save / Call | open `save` / `load`; active slot highlighted; Mn → `preset.save` + `master.read` / `preset.recall` + `master.read` + `channel.read_all`; close |
| Export / Import | system save/open dialog filtered to `*.dat`; then `preset.export` / `preset.import` with progress text "n / total" and a result line; dialog stays open showing the result |
| EQ RST | open `eq_reset`; current / all / cancel per research C5 |
| any main-window control while a dialog is open | ignored |

## Look

Colours from `layout.json colors` plus new `dialog_title` (dark blue), `dialog_body` (mid grey),
`dialog_text`, `menu_bg`, `menu_hover` (= selection blue), `route_bg`, `route_row_alt`,
`route_left` (orange), `route_right` (blue). Own inline SVG for ×, arrows (↓ →), ▸, check marks.
Texts in our own wording where the original's are clipped or misspelt (D7).
