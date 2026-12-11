#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Metrics of the mixer window (SC-003..SC-005): 5 launches (start to ready with all ten channels),
# idle 10 s, then a 10 s drag loop alternating band 12 of CH1 and the CH2 fader. Numbers go to
# $RUN/metrics.json (metrics_calc.py summarise); the bundle sizes are added by measure.sh app.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"
PROCSTAT=$OCTAPRO_HOME/app/vm/procstat.py
CALC=$OCTAPRO_HOME/app/vm/metrics_calc.py

stop_app() { # pid
  kill "$1" 2>/dev/null; sleep 0.5
  pkill -f 'dist/octapro-engine/octapro-engine' 2>/dev/null
  sleep 1.5
}
wait_ready() { # file timeout
  local end=$((SECONDS + $2))
  while [ $SECONDS -lt $end ]; do grep -q '"ready"' "$1" 2>/dev/null && return 0; sleep 0.1; done
  return 1
}
start() { # metrics-file
  env OCTAPRO_METRICS_FILE="$1" OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE="$ENGINE" \
    WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1 "$APPBIN" >/dev/null 2>&1 &
  pid=$!
}

for i in 1 2 3 4 5; do
  f=$RUN/launch-$i.jsonl; : >"$f"
  date +%s%3N >"$RUN/launch-$i.t0"
  start "$f"
  wait_ready "$f" 20 || { note "FAIL: launch $i never became ready"; stop_app $pid; exit 1; }
  stop_app $pid
done

: >"$RUN/drag.jsonl"
start "$RUN/drag.jsonl"
wait_ready "$RUN/drag.jsonl" 20 || { note "FAIL: measured launch not ready"; stop_app $pid; exit 1; }
wid=$(wait_window '^OctaPro' 10) || { note "FAIL: no window"; stop_app $pid; exit 1; }
xdotool windowmove "$wid" 0 0 2>/dev/null
xdotool windowfocus "$wid" 2>/dev/null
sleep 2
xdotool mousemove 1195 456 sleep 0.2 mousedown 1 sleep 0.1 mouseup 1 sleep 0.3
"$ACT" "idle: window drawn" idle || exit 1
python3 "$PROCSTAT" --pid "$pid" --seconds 10 >"$RUN/idle.json"

python3 "$PROCSTAT" --pid "$pid" --seconds 10 >"$RUN/drag.json" &
sp=$!
export DRAG_STEPS=40 DRAG_SLEEP=0.02
t_end=$((SECONDS + 10)); n=0
read -r bx0 by0 < <(xy point --freq 250 --gain 0)
read -r bx1 by1 < <(xy point --freq 250 --gain 6)
read -r fx0 fy0 < <(xy fader --ch 2 --db -10)
read -r fx1 fy1 < <(xy fader --ch 2 --db -40)
while [ $SECONDS -lt $t_end ]; do
  if [ $((n % 2)) = 0 ]; then
    mapfile -t args < <(drag_args "$bx0" "$by0" "$bx1" "$by1")
    xdotool "${args[@]}"
    mapfile -t args < <(drag_args "$bx1" "$by1" "$bx0" "$by0")
  else
    mapfile -t args < <(drag_args "$fx0" "$fy0" "$fx1" "$fy1")
    xdotool "${args[@]}"
    mapfile -t args < <(drag_args "$fx1" "$fy1" "$fx0" "$fy0")
  fi
  xdotool "${args[@]}"
  n=$((n + 1))
done
wait $sp
"$ACT" "after the drag loop" drag || exit 1
stop_app "$pid"
PYTHONPATH=${PYTHONPATH_GUEST:-} python3 "$CALC" summarise "$RUN" app "$RUN/metrics.json" || { note "FAIL: summarise"; exit 1; }
note "metrics written to metrics.json"
