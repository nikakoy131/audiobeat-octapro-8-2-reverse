# metrics-common.sh — shared body of metrics-web / metrics-slint (sourced; runs INSIDE the guest).
# 5 launches (start_to_ready), idle 10 s, scripted drag loop 10 s on CH1 band 12; the numbers are
# written to $RUN/metrics.json by metrics_calc.py (Measurement records, data-model.md).
. "$OCTAPRO_HOME/app/vm/scenarios/eq-common.sh"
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

run_metrics() { # target, command...
  local target=$1; shift
  local i f pid
  for i in 1 2 3 4 5; do
    f=$RUN/launch-$i.jsonl; : >"$f"
    date +%s%3N >"$RUN/launch-$i.t0"
    env OCTAPRO_METRICS_FILE="$f" "$@" >/dev/null 2>&1 &
    pid=$!
    wait_ready "$f" 20 || { note "FAIL: launch $i never became ready"; stop_app $pid; return 1; }
    stop_app $pid
  done
  : >"$RUN/drag.jsonl"
  env OCTAPRO_METRICS_FILE="$RUN/drag.jsonl" "$@" >/dev/null 2>&1 &
  pid=$!
  wait_ready "$RUN/drag.jsonl" 20 || { note "FAIL: measured launch not ready"; stop_app $pid; return 1; }
  wid=$(wait_window 'OctaPro \(prototype' 10) || { note "FAIL: no window"; stop_app $pid; return 1; }
  xdotool windowmove "$wid" 0 0 2>/dev/null
  sleep 2
  "$ACT" "idle: CH1 drawn" idle || return 1
  python3 "$PROCSTAT" --pid "$pid" --seconds 10 >"$RUN/idle.json"

  python3 "$PROCSTAT" --pid "$pid" --seconds 10 >"$RUN/drag.json" &
  export DRAG_STEPS=40 DRAG_SLEEP=0.02
  local sp=$! t_end=$((SECONDS + 10)) up=1
  read -r x0 y0 < <(xy point --freq 250 --gain 0)
  read -r x1 y1 < <(xy point --freq 250 --gain 6)
  while [ $SECONDS -lt $t_end ]; do
    if [ $up = 1 ]; then mapfile -t args < <(drag_args "$x0" "$y0" "$x1" "$y1"); else
      mapfile -t args < <(drag_args "$x1" "$y1" "$x0" "$y0"); fi
    xdotool "${args[@]}"
    up=$((1 - up))
  done
  wait $sp
  "$ACT" "after the drag loop" drag || return 1
  stop_app "$pid"
  PYTHONPATH=$PYTHONPATH_GUEST python3 "$CALC" summarise "$RUN" "$target" "$RUN/metrics.json" || { note "FAIL: summarise"; return 1; }
  note "metrics written to metrics.json"
}
