#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 004 FR-001: the drop-down popup looks and covers like the original's (24 px rows, opaque
# #757575 fill, double border, hover-only #00a3f7 row, hovered combo #363636).
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

# px <shot-glob> <x> <y> <#colour> <what> : fail the scenario when the pixel is off
px() {
  local f; f=$(ls "$RUN"/*-"$1".png 2>/dev/null | tail -1)
  local got; got=$(python3 "$PIXEL" "$f" "$2" "$3" --expect "$4" --tol 8) \
    || { note "FAIL: $5 at ($2,$3) is $got, expected $4"; close_app; exit 1; }
  note "ok: $5 ($got)"
}

launch_app || exit 1
"$ACT" "open: CH1" open || exit 1

# HPF type: 3 rows, popup directly below the combo, hides the freq slider under it
read -r cx cb < <(xy corner hpf_type)
read -r mx my < <(xy element hpf_type)
WAIT=0.5 "$ACT" "hover the closed combo" hover-closed -- mousemove "$mx" "$my" sleep 0.3 || exit 1
px hover-closed $((cx + 3)) $((my - 6)) '#363636' "hovered closed combo fill"
WAIT=0.5 "$ACT" "open HPF type" - -- click 1 || exit 1
WAIT=0.5 "$ACT" "hover row 3" hpf-type-open -- mousemove $((cx + 30)) $((cb + 2 + 48 + 12)) sleep 0.4 || exit 1
px hpf-type-open $((cx + 30)) $((cb)) '#aeaeae' "outer border row"
px hpf-type-open $((cx + 30)) $((cb + 1)) '#0451d1' "inner border row"
px hpf-type-open $((cx + 30)) $((cb + 2 + 12)) '#757575' "row 1 fill (the current value is not highlighted)"
px hpf-type-open $((cx + 30)) $((cb + 2 + 48 + 20)) '#00a3f7' "hovered row 3"
px hpf-type-open $((cx + 30)) $((cb + 76 - 1)) '#aeaeae' "bottom border: 3 rows = 76 px"
read -r sx sy < <(xy xslider --kind hpf --hz 8000)
px hpf-type-open "$sx" "$((sy + 0))" '#757575' "the popup hides the freq slider below it"
keys "Escape closes" closed Escape || exit 1

# slope (8 rows), speaker CH3 (6 rows), low source (4 rows)
read -r cx cb < <(xy corner hpf_slope)
read -r mx my < <(xy element hpf_slope)
WAIT=0.5 "$ACT" "open HPF slope" - -- mousemove "$mx" "$my" sleep 0.3 click 1 || exit 1
WAIT=0.5 "$ACT" "pointer off the list" hpf-slope-open -- mousemove $((cx + 30)) $((cb + 196 + 20)) sleep 0.3 || exit 1
px hpf-slope-open $((cx + 30)) $((cb + 196 - 1)) '#aeaeae' "slope popup bottom border: 8 rows = 196 px"
px hpf-slope-open $((cx + 70)) $((cb + 2 + 24 * 7 + 12)) '#757575' "no row highlighted when the pointer is outside"
keys "Escape" - Escape || exit 1
read -r mx my < <(xy element spk_3)
read -r cx cb < <(xy corner spk_3)
WAIT=0.5 "$ACT" "open speaker CH3" - -- mousemove "$mx" "$my" sleep 0.3 click 1 || exit 1
WAIT=0.5 "$ACT" "pointer off" spk3-open -- mousemove 1190 300 sleep 0.3 || exit 1
px spk3-open $((cx + 20)) $((cb + 148 - 1)) '#aeaeae' "speaker popup bottom border: 6 rows = 148 px"
px spk3-open $((cx + 55)) $((cb + 40)) '#757575' "speaker popup covers the fader below"
keys "Escape" - Escape || exit 1
read -r mx my < <(xy element lo_select)
read -r cx cb < <(xy corner lo_select)
WAIT=0.5 "$ACT" "open low source" - -- mousemove "$mx" "$my" sleep 0.3 click 1 || exit 1
WAIT=0.5 "$ACT" "pointer off" low-open -- mousemove 1190 300 sleep 0.3 || exit 1
px low-open $((cx + 20)) $((cb + 100 - 1)) '#aeaeae' "low source popup bottom border: 4 rows = 100 px"
keys "Escape" - Escape || exit 1

# keyboard on the focused closed combo: Down picks the next slope at once; open + Home + Return
read -r mx my < <(xy element hpf_slope)
WAIT=0.5 "$ACT" "focus slope combo (click opens)" - -- mousemove "$mx" "$my" sleep 0.3 click 1 || exit 1
keys "Escape (closed, focus stays)" - Escape || exit 1
keys "Down: 30 dB" slope-down Down || exit 1
keys "Up: back to 24 dB" slope-up Up || exit 1
WAIT=0.5 "$ACT" "open with the mouse" - -- click 1 || exit 1
keys "Home" - Home || exit 1
keys "Return picks 6 dB" slope-home Return || exit 1
snap_dump final
close_app
