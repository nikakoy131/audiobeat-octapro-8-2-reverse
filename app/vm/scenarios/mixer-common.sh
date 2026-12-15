# mixer-common.sh — shared steps of the mixer-* scenarios (sourced; runs INSIDE the guest).
# Contract: specs/002-main-mixer-screen/contracts/vm-harness.md. Coordinates only from geom.py
# (app/shared/layout.json). Gotchas: no window manager (window placed with xdotool, focus set by
# hand, the first click after launch may be dropped), and `xdotool type` swallows every following
# argument, so typing is always the last argument of its own act.sh call.
. "$OCTAPRO_HOME/app/vm/guest-lib.sh"
ENGINE=$OCTAPRO_HOME/app/engine/dist/octapro-engine/octapro-engine
APPBIN=$OCTAPRO_HOME/app/bin/octapro-tauri
SHIM=$OCTAPRO_HOME/app/vm/shim.sh
DUMP=$RUN/layout-dump.json

xy() { python3 "$GEOM" "$@"; }

# launch_app [extra env...] : start the app, wait for the window and the green button
launch_app() {
  # feature 007: OCTAPRO_LINK_SIM (a link profile) is passed through to the engine.
  # feature 009: OCTAPRO_BLE_SIM_SCAN (scan simulation) and OCTAPRO_BLE_KIND (ble-sim scanning while
  # on USB) are passed through; OCTAPRO_TRANSPORT set but empty launches without the variable.
  local tenv=(OCTAPRO_TRANSPORT="${OCTAPRO_TRANSPORT:-hid}")
  [ "${OCTAPRO_TRANSPORT+x}" = x ] && [ -z "$OCTAPRO_TRANSPORT" ] && tenv=(-u OCTAPRO_TRANSPORT)
  env "${tenv[@]}" OCTAPRO_ENGINE="$ENGINE" OCTAPRO_LAYOUT_DUMP="$DUMP" \
    ${OCTAPRO_LINK_SIM:+OCTAPRO_LINK_SIM="$OCTAPRO_LINK_SIM"} OCTAPRO_LINK_LOG="$RUN/engine-link.log" \
    ${OCTAPRO_BLE_SIM_SCAN:+OCTAPRO_BLE_SIM_SCAN="$OCTAPRO_BLE_SIM_SCAN"} \
    ${OCTAPRO_BLE_KIND:+OCTAPRO_BLE_KIND="$OCTAPRO_BLE_KIND"} \
    WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1 "$@" "$APPBIN" >"$RUN/app.log" 2>&1 &
  APP=$!
  wid=$(wait_window '^OctaPro' 20) || { note "FAIL: no window"; return 1; }
  xdotool windowmove "$wid" 0 0 2>/dev/null
  xdotool windowfocus "$wid" 2>/dev/null
  sleep 1
  # the first click may be dropped: spend it on an inert spot (the window's empty right edge)
  xdotool mousemove 1195 456 sleep 0.2 mousedown 1 sleep 0.1 mouseup 1 sleep 0.3
  [ "${WAIT_GREEN:-1}" = 1 ] || return 0
  wait_badge "$GREEN" 15 >/dev/null || { "$ACT" "button not green" fail; note "FAIL: button not green"; return 1; }
  wait_dump 10 || note "WARN: no layout dump after 10 s"
  sleep 1
}

# wait_dump <timeout-s> : the app wrote its layout dump (after the first populated draw)
wait_dump() {
  local end=$((SECONDS + $1))
  while [ $SECONDS -lt $end ]; do [ -s "$DUMP" ] && return 0; sleep 0.3; done
  return 1
}

# snap_dump <name> : keep the current layout dump as $RUN/dump-<name>.json
snap_dump() { sleep 0.4; cp "$DUMP" "$RUN/dump-$1.json" 2>/dev/null; }

# click <label> <shot> <element-id> : click the centre of an element
click() {
  read -r x y < <(xy element "$3")
  "$ACT" "$1" "$2" -- mousemove "$x" "$y" sleep 0.2 click 1
}

# click_at <label> <shot> x y
click_at() { "$ACT" "$1" "$2" -- mousemove "$3" "$4" sleep 0.2 click 1; }

# drag_args <x0> <y0> <x1> <y1> : xdotool chain for press, interpolated moves, release
drag_args() {
  local x0=$1 y0=$2 x1=$3 y1=$4 i n=${DRAG_STEPS:-8}
  printf '%s\n' mousemove "$x0" "$y0" sleep 0.15 mousedown 1 sleep 0.15
  for ((i = 1; i <= n; i++)); do
    printf '%s\n' mousemove "$(( x0 + (x1 - x0) * i / n ))" "$(( y0 + (y1 - y0) * i / n ))" sleep "${DRAG_SLEEP:-0.06}"
  done
  printf '%s\n' sleep 0.15 mouseup 1
}

# drag <label> <shot> x0 y0 x1 y1
drag() {
  mapfile -t args < <(drag_args "$3" "$4" "$5" "$6")
  WAIT=1.2 "$ACT" "$1" "$2" -- "${args[@]}"
}

# type_into <label> <shot> <element-id> <text> : double-click, select all, type, Enter
type_into() {
  read -r x y < <(xy element "$3")
  WAIT=0.3 "$ACT" "$1 select" - -- mousemove "$x" "$y" sleep 0.3 click --repeat 2 --delay 120 1 sleep 0.4 key ctrl+a
  WAIT=0.3 "$ACT" "$1 type" - -- type --delay 100 -- "$4"
  WAIT=0.8 "$ACT" "$1" "$2" -- key Return
}

# copy_back <guest-file> <name> : keep a file the app wrote (e.g. an exported .dat) in the run dir
copy_back() { cp "$1" "$RUN/$2" 2>/dev/null; }

# pick <label> <shot> <dropdown-id> <item-index> : open a drop-down, click entry <index> (0-based);
# the popup starts right below the head, entries are 24 px high inside a 2 px frame (theme.css .dd)
pick() {
  read -r x y < <(xy element "$3")
  read -r _ by < <(xy bottom "$3")
  WAIT=0.4 "$ACT" "$1 open" - -- mousemove "$x" "$y" sleep 0.2 click 1
  WAIT=0.8 "$ACT" "$1" "$2" -- mousemove "$x" $((by + 2 + 24 * $4 + 12)) sleep 0.2 click 1
}

# close_app : ask the window to close like a window manager and wait for the engine to go away
close_app() {
  # GTK creates more than one window with the title; ask each (only the toplevel handles it)
  for w in $(xdotool search --name '^OctaPro' 2>/dev/null); do
    python3 "$OCTAPRO_HOME/app/vm/wm_close.py" "$w"
  done
  for _ in $(seq 1 15); do pgrep -f 'dist/octapro-engine/octapro-engine' >/dev/null || break; sleep 0.2; done
}

# key <label> <shot> <xdotool key args...> : send keys to the window under the pointer
keys() { local l=$1 s=$2; shift 2; WAIT=0.6 "$ACT" "$l" "$s" -- key "$@"; }

# type_xy <label> <shot> x y <text> : click at a point (opens an editable cell), select all, type, Enter
type_xy() {
  WAIT=0.3 "$ACT" "$1 select" - -- mousemove "$3" "$4" sleep 0.3 click 1 sleep 0.4 key ctrl+a
  WAIT=0.3 "$ACT" "$1 type" - -- type --delay 100 -- "$5"
  WAIT=0.8 "$ACT" "$1" "$2" -- key Return
}

# route_cell <label> <shot> <ch> <col> <text> : type into a route-matrix cell
route_cell() {
  read -r cx cy < <(xy rtcell --ch "$3" --col "$4")
  type_xy "$1" "$2" "$cx" "$cy" "$5"
}

# wait_text <value-id> <text> <timeout-s> : poll the layout dump until the value shows; prints ms
wait_text() {
  local t0 end; t0=$(date +%s%N); end=$((SECONDS + ${3:-5}))
  while [ $SECONDS -le $end ]; do
    local v
    v=$(python3 - "$DUMP" "$1" 2>/dev/null <<'PY'
import json, sys
print(json.load(open(sys.argv[1])).get("values", {}).get(sys.argv[2], "").strip())
PY
)
    if [ "$v" = "$2" ] || { [ "${PREFIX:-0}" = 1 ] && [ "${v#"$2"}" != "$v" ]; }; then echo $(( ($(date +%s%N) - t0) / 1000000 )); return 0; fi
    sleep 0.1
  done
  return 1
}

# record_time <label> <ms> <limit-ms> : add a timing line to steps.jsonl (fails the step above the limit)
record_time() {
  python3 - "$RUN" "$1" "$2" "$3" <<'PY'
import json, sys
run, label, ms, limit = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
n = sum(1 for _ in open(f"{run}/steps.jsonl")) + 1
ok = ms <= limit
print(json.dumps({"n": n, "name": label, "screenshot": None, "ok": ok, "ms": ms, "limit_ms": limit,
                  "note": "" if ok else f"{ms} ms > {limit} ms"}), file=open(f"{run}/steps.jsonl", "a"))
sys.exit(0 if ok else 1)
PY
}

# chooser_path <label> <shot> <path> : the GTK file chooser is open; screenshot it, type the path, Enter
chooser_path() {
  WAIT=2.5 "$ACT" "$1 (chooser)" "$2" || return 1
  # no window manager: keys go to the window under the pointer, so park it on the chooser
  WAIT=0.3 "$ACT" "$1 focus" - -- mousemove 600 450
  WAIT=0.8 "$ACT" "$1 location" - -- key ctrl+l
  WAIT=0.5 "$ACT" "$1 path" - -- type --delay 40 -- "$3"
  WAIT=0.5 "$ACT" "$1 confirm" - -- key Return
}

# wait_visible <id> <timeout-s> : poll the dump until the element has a non-empty rectangle; prints ms
wait_visible() {
  local t0 end; t0=${T0:-$(date +%s%N)}; end=$((SECONDS + ${2:-5}))
  while [ $SECONDS -le $end ]; do
    if python3 - "$DUMP" "$1" 2>/dev/null <<'PY'
import json, sys
r = json.load(open(sys.argv[1])).get("elements", {}).get(sys.argv[2])
sys.exit(0 if r and r["w"] > 0 and r["h"] > 0 else 1)
PY
    then echo $(( ($(date +%s%N) - t0) / 1000000 )); return 0; fi
    sleep 0.05
  done
  return 1
}

# open_timed <label> <click-id> <wait-id> : click an element and time click -> element in the dump
open_timed() {
  read -r ox oy < <(xy element "$2")
  WAIT=0.2 "$ACT" "$1 (move)" - -- mousemove "$ox" "$oy" sleep 0.2
  rm -f "$DUMP"
  T0=$(date +%s%N)
  DISPLAY=${DISPLAY:-:99} xdotool click 1
  ms=$(T0=$T0 wait_visible "$3" 5) || { note "FAIL: $1: $3 never appeared"; return 1; }
  record_time "$1: click to dump" "$ms" "${OPEN_LIMIT_MS:-300}"
}

# --- feature 007: link indicator ------------------------------------------------------------

# link_field <field> : print link.<field> (text | level | visible) from the current layout dump
link_field() {
  python3 - "$DUMP" "$1" 2>/dev/null <<'PY'
import json, sys
print(json.load(open(sys.argv[1])).get("link", {}).get(sys.argv[2], ""))
PY
}

# wait_link <regex> <timeout-s> : poll the dump until link.text matches; prints the text
wait_link() {
  local end=$((SECONDS + ${2:-10})) t
  while [ $SECONDS -le $end ]; do
    t=$(link_field text)
    if [[ "$t" =~ $1 ]]; then echo "$t"; return 0; fi
    sleep 0.2
  done
  return 1
}

# link_level_is <level> : the indicator's level (good|slow|very_slow|stalled) is <level> now
link_level_is() { [ "$(link_field level)" = "$1" ]; }

# dump_pending : the number of controls marked pending in the current dump
dump_pending() {
  python3 - "$DUMP" 2>/dev/null <<'PY'
import json, sys
print(len(json.load(open(sys.argv[1])).get("pending", [])))
PY
}

# dump_unloaded : the number of channel strips marked unloaded (dimmed) in the current dump
dump_unloaded() {
  python3 - "$DUMP" 2>/dev/null <<'PY'
import json, sys
print(len(json.load(open(sys.argv[1])).get("unloaded", [])))
PY
}

# wait_loaded <timeout-s> : poll until no channel strip is marked unloaded (progressive read done)
wait_loaded() {
  local end=$((SECONDS + ${1:-30}))
  while [ $SECONDS -le $end ]; do
    [ "$(dump_unloaded)" = 0 ] && return 0
    sleep 0.3
  done
  return 1
}

# wait_pending <count> <timeout-s> : poll until exactly <count> controls are marked pending
wait_pending() {
  local end=$((SECONDS + ${2:-30}))
  while [ $SECONDS -le $end ]; do
    [ "$(dump_pending)" = "$1" ] && return 0
    sleep 0.3
  done
  return 1
}

# wait_pending_above <n> <timeout-s> : poll until more than <n> controls are marked pending
wait_pending_above() {
  local end=$((SECONDS + ${2:-10})) c
  while [ $SECONDS -le $end ]; do
    c=$(dump_pending)
    [ "${c:-0}" -gt "$1" ] 2>/dev/null && return 0
    sleep 0.2
  done
  return 1
}

# dump_value <id> : the text of window value <id> in the current dump
dump_value() {
  python3 - "$DUMP" "$1" 2>/dev/null <<'PY'
import json, sys
print(json.load(open(sys.argv[1])).get("values", {}).get(sys.argv[2], ""))
PY
}

# --- feature 009: connection UX ---------------------------------------------------------------

# wait_value <id> <regex> <timeout-s> : poll the dump until window value <id> matches the regex
wait_value() {
  local end=$((SECONDS + ${3:-5}))
  while [ $SECONDS -le $end ]; do
    python3 - "$DUMP" "$1" "$2" 2>/dev/null <<'PY' && return 0
import json, re, sys
v = json.load(open(sys.argv[1])).get("values", {}).get(sys.argv[2], "")
sys.exit(0 if re.search(sys.argv[3], v) else 1)
PY
    sleep 0.2
  done
  return 1
}

# dump_field <section> <id> : a dump section entry (states, items, titles, classes), JSON text
dump_field() {
  python3 - "$DUMP" "$1" "$2" 2>/dev/null <<'PY'
import json, sys
v = json.load(open(sys.argv[1])).get(sys.argv[2], {}).get(sys.argv[3], "")
print(v if isinstance(v, str) else json.dumps(v, sort_keys=True))
PY
}

# wait_field <section> <id> <regex> <timeout-s> : poll until dump_field matches
wait_field() {
  local end=$((SECONDS + ${4:-5}))
  while [ $SECONDS -le $end ]; do
    [[ "$(dump_field "$1" "$2")" =~ $3 ]] && return 0
    sleep 0.2
  done
  return 1
}

# reset_saved_config : forget a saved transport / Bluetooth amp left by an earlier scenario
reset_saved_config() { rm -f "$HOME"/.config/octapro/*.json 2>/dev/null; true; }
