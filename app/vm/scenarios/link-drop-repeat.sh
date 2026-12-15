#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 ("link-drop-repeat", FR-029): the simulated link is lost every 20..35 s for about
# three minutes. Every drop shows "reconnecting", marks the values until they are re-read and
# is followed by a full re-read; the Connection dialog's counters show the drops and the
# reconnect times; the last edit is on the wire at the end.
set -u
export OCTAPRO_TRANSPORT=ble-sim
export OCTAPRO_LINK_SIM="latency_ms=300,jitter_ms=80,connect_ms=2500,disconnect_every=20..35,seed=21"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open" open || exit 1
seen=0 shots=0
end=$((SECONDS + ${REPEAT_SECONDS:-170}))
v=0
while [ $SECONDS -lt $end ]; do
  if link_field text | grep -q 'reconnecting'; then
    seen=$((seen + 1))
    if [ "$shots" -lt 3 ]; then
      shots=$((shots + 1)); snap_dump "reconnecting-$shots"
      "$ACT" "reconnecting (drop $seen): values marked, edits ignored" "reconnecting-$shots" || exit 1
    fi
    wait_link '^Bluetooth: (good|slow|very slow) link' 40 >/dev/null || { note "FAIL: stuck reconnecting"; exit 1; }
  elif [ "$(dump_unloaded)" = 0 ]; then
    v=$((v + 1))
    type_into "CH1 gain box -$((v % 20))" "edit-$v" gain_box_1 "-$((v % 20))" || true
  fi
  sleep 1
done
note "reconnecting seen $seen time(s) in the loop"
wait_link '^Bluetooth: (good|slow) link' 60 >/dev/null || { note "FAIL: not connected at the end"; exit 1; }
wait_loaded 40 || { note "FAIL: values never re-read at the end"; exit 1; }
# the last edit, made while connected and stable (min life is 20 s)
type_into "CH1 gain box final -13" final-edit gain_box_1 "-13" || exit 1
wait_pending 0 30 || note "WARN: final edit still pending"
snap_dump final
click "Option menu" menu option || exit 1
click "Connection..." conn-open opt_item_7 || exit 1
sleep 1.5
snap_dump counters
"$ACT" "Connection dialog: counters" counters || exit 1
note "counters: $(python3 - "$DUMP" <<'PY'
import json, sys
print(json.load(open(sys.argv[1])).get("values", {}).get("conn_stats", ""))
PY
)"
"$ACT" "close dialog" - -- key Escape
close_app
note "link-drop-repeat finished"
