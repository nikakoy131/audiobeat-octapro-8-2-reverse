#!/usr/bin/env bash
# target: original-app
# Local-only evidence run (feature 003, research.md C4/C5): drive the ORIGINAL vendor app under
# wine against the emulated amp to learn (a) whether EQ RST asks a question, (b) which routing
# bank each low source writes for IN-1..IN-6, (c) what the matrix RST does. Never confirms a
# dialog. Markers (`### <label>`) feed app/vm/routemap.py; screenshots land in
# app/vm/out/ui-reference/<run_id>/ and are never committed.
# Screen coordinates = window-relative reference rectangles (layout.json) + origin (200, 150).
set -u
export WINEPREFIX=${OCTAPRO_VM_WINEPREFIX:-$HOME/.wine} WINEARCH=win32 WINEDEBUG=-all
wineserver -k 2>/dev/null; sleep 1
LAB=${OCTAPRO_VM_LAB:-$HOME/lab}
APP=${OCTAPRO_VM_VENDOR_APP:-$(ls "$LAB"/Audiobeat*.exe "$LAB"/*.exe 2>/dev/null | head -1)}
[ -n "$APP" ] || { echo "original app not found in $LAB" >&2; exit 1; }
(cd "$LAB" && wine "$APP" >"$RUN/wine.log" 2>&1 </dev/null &)
for _ in $(seq 1 60); do
  [ "$(xdotool search --onlyvisible --name . 2>/dev/null | wc -l)" -gt 0 ] && break
  sleep 1
done
sleep "${APP_SETTLE:-15}"

click() { WAIT=${W:-1.0} "$ACT" "$1" "$2" -- mousemove "$3" "$4" sleep 0.2 click 1; }
cell_x() { echo $((255 + 78 * ($1 - 1))); }          # matrix column 1..14
cell_y() { echo $((279 + 34 * ($1 - 1))); }          # matrix row 1..10
type_cell() { # label row col value
  click "$1 select" - "$(cell_x "$3")" "$(cell_y "$2")"
  WAIT=0.3 "$ACT" "$1 all" - -- key ctrl+a
  WAIT=0.3 "$ACT" "$1 type" - -- type --delay 100 -- "$4"
  WAIT=0.8 "$ACT" "$1" - -- key Return
}
low_source() { # label index(0..3): head at (1060,190), entries 24 px apart from y=215
  click "$1 open" - 1060 190
  click "$1" - 1050 $((215 + 24 * $2))
}

# connect, close the tips window
WAIT=12 "$ACT" "connect" connecting -- mousemove 473 188 click 1
WAIT=1.5 "$ACT" "close tips" connected -- search --name '^Audiobeat_OctaPro_8$' windowunmap %@

# EQ RST: never confirm; Escape then a click on the title-bar-free window edge as cancel
click "eq-rst" eq-rst 229 546
"$ACT" "eq-rst cancel" - -- key Escape

# matrix on, cell edit state, Escape
click "route on" route-on 1220 162
click "cell edit state" cell-edit "$(cell_x 7)" "$(cell_y 1)"
"$ACT" "cell edit escape" - -- key Escape

# distinct value per low source into an IN cell
low_source "src high_level" 0; type_cell "in:high_level:37" 3 3 37
low_source "src low_level" 1;  type_cell "in:low_level:38" 4 4 38
low_source "src optical" 2;    type_cell "in:optical:39" 5 5 39
low_source "src usb_audio" 3;  type_cell "in:usb_audio:40" 6 6 40
WAIT=1.5 "$ACT" "snap matrix" matrix-after -- sleep 0.1

# matrix RST (screenshot; cancel a dialog by Escape, never confirm)
click "matrix-rst" matrix-rst 1336 245
"$ACT" "matrix-rst cancel" - -- key Escape
click "route off" route-off 1220 162
exit 0
