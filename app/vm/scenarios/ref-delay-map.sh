#!/usr/bin/env bash
# target: original-app
# Local-only: run the ORIGINAL vendor app under wine against the emulated amp and type a
# distinct delay (k/10 ms) into each of the ten car-marker value fields, then 1 in the IN unit.
# The shim log (### marker k / ### inch) is turned into delay-map.json by app/vm/delaymap.py.
# Only value fields are edited; no dialog is opened or confirmed. Output stays local-only.
set -u
export WINEPREFIX=${OCTAPRO_VM_WINEPREFIX:-$HOME/.wine} WINEARCH=win32 WINEDEBUG=-all
export DISPLAY=${DISPLAY:-:99}
wineserver -k 2>/dev/null; sleep 1
LAB=${OCTAPRO_VM_LAB:-$HOME/lab}
APP=${OCTAPRO_VM_VENDOR_APP:-$(ls "$LAB"/Audiobeat*.exe "$LAB"/*.exe 2>/dev/null | head -1)}
[ -n "$APP" ] || { echo "original app not found in $LAB" >&2; exit 1; }
GEOM=$OCTAPRO_HOME/app/vm/geom.py
OX=200; OY=150   # window offset on the 1600x1000 screen (no window manager)
(cd "$LAB" && wine "$APP" >"$RUN/wine.log" 2>&1 </dev/null &)
for _ in $(seq 1 60); do
  [ "$(xdotool search --onlyvisible --name . 2>/dev/null | wc -l)" -gt 0 ] && break
  sleep 1
done
sleep "${APP_SETTLE:-15}"
read -r cx cy < <(python3 "$GEOM" element connect)
WAIT=12 "$ACT" "connecting" connecting -- mousemove $((cx + OX)) $((cy + OY)) click 1
WAIT=1.5 "$ACT" "close tips window" connected -- search --name '^Audiobeat_OctaPro_8$' windowunmap '%@'
fmt() { python3 -c "print(f'{$1/10:g}')"; }
edit() { # label shot x y text   (double-click selects part of the text: select all, type, Enter)
  # xdotool `type` swallows every following argument, so it is the last argument of its own call
  WAIT=0.3 "$ACT" "$1 select" - -- mousemove $(($3 + OX)) $(($4 + OY)) sleep 0.3 click 1 sleep 1.2 \
    click --repeat 2 --delay 120 1 sleep 0.4 key ctrl+a
  WAIT=0.3 "$ACT" "$1 type" - -- type --delay 120 "$5"
  WAIT=0.5 "$ACT" "$1" "$2" -- key Return
}
for k in 1 2 3 4 5 6 7 8 9 10; do
  read -r mx my < <(python3 "$GEOM" marker --k "$k" --value)
  edit "marker $k" "marker-$k" "$mx" "$my" "$(fmt "$k")"
done
read -r ux uy < <(python3 "$GEOM" element unit_in)
WAIT=0.8 "$ACT" "unit IN" unit-in -- mousemove $((ux + OX)) $((uy + OY)) click 1
read -r mx my < <(python3 "$GEOM" marker --k 1 --value)
edit "inch" inch "$mx" "$my" 1
read -r ux uy < <(python3 "$GEOM" element unit_ms)
WAIT=0.8 "$ACT" "unit MS" unit-ms -- mousemove $((ux + OX)) $((uy + OY)) click 1
WAIT=0.5 "$ACT" "done" -
python3 "$OCTAPRO_HOME/app/vm/delaymap.py" "$RUN/shim.log" --out "$RUN/delay-map.json" >"$RUN/delay-map.txt" 2>&1
cat "$RUN/delay-map.txt"
exit 0
