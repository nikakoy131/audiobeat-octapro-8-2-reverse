# guest-lib.sh — helpers sourced by app scenarios (runs INSIDE the guest). Needs $RUN,
# $OCTAPRO_HOME, DISPLAY and ImageMagick `import`.
GEOM=$OCTAPRO_HOME/app/vm/geom.py
PIXEL=$OCTAPRO_HOME/app/vm/pixel.py
GREEN='#2d9279'; RED='#791d1a'

# wait_window <name-regex> <timeout-s> : prints the window id
wait_window() {
  local end=$((SECONDS + $2)) id
  while [ $SECONDS -lt $end ]; do
    id=$(xdotool search --name "$1" 2>/dev/null | head -1)
    [ -n "$id" ] && { echo "$id"; return 0; }
    sleep 0.3
  done
  return 1
}

# badge_is <#colour> : true when the badge's left edge pixel has that colour
badge_is() {
  read -r bx by < <(python3 "$GEOM" badge)
  local rect; rect=$(python3 - <<PY
import json
r = json.load(open("$OCTAPRO_HOME/app/shared/layout.json"))["regions"]["badge"]
print(r["x"] + 4, r["y"] + r["h"] // 2)
PY
)
  read -r px py <<<"$rect"
  import -window root -crop 6x6+$((px-3))+$((py-3)) +repage -depth 8 -define png:color-type=2 "$RUN/badge-probe.png" 2>/dev/null || return 1
  python3 "$PIXEL" "$RUN/badge-probe.png" 3 3 --expect "$1" --tol 24 >/dev/null
}

# wait_badge <#colour> <timeout-s> : returns 0 and prints elapsed seconds when reached
wait_badge() {
  local t0 end; t0=$(date +%s.%N); end=$((SECONDS + $2))
  while [ $SECONDS -le $end ]; do
    if badge_is "$1"; then python3 -c "print(round($(date +%s.%N)-$t0,1))"; return 0; fi
    sleep 0.25
  done
  return 1
}

# note <text> : append a line to the scenario's notes (shown in summary)
note() { echo "$*" | tee -a "$RUN/notes.txt"; }
