#!/usr/bin/env bash
# guest-run.sh <scenario> <run_id>      (runs INSIDE the guest, called by run-scenario.sh)
# Xvfb :99, fresh uhid shim with a new hidraw node, then app/vm/scenarios/<scenario>.sh.
set -uo pipefail
name=$1; run_id=$2
export OCTAPRO_HOME=$HOME/octapro
export OCTAPRO_VM_LAB=${OCTAPRO_VM_LAB:-$HOME/lab}
export RUN=$HOME/run/$run_id/$name DISPLAY=:99 ACT=$OCTAPRO_HOME/app/vm/act.sh
export TERMWIN=$OCTAPRO_HOME/app/vm/termwin.sh
export PYTHONPATH_GUEST=$OCTAPRO_HOME/src:$OCTAPRO_HOME/.guest-site
mkdir -p "$RUN"

cleanup() {
  [ "${KEEP:-0}" = 1 ] && return
  [ -f "$RUN/termwin.pid" ] && kill "$(cat "$RUN/termwin.pid")" 2>/dev/null
  sudo -n pkill -f 'scripts/uhid_shim.py' 2>/dev/null
  pkill -f "Xvfb :99" 2>/dev/null
  wineserver -k 2>/dev/null
  true
}
trap cleanup EXIT

pkill -f "Xvfb :99" 2>/dev/null; sudo -n pkill -f 'scripts/uhid_shim.py' 2>/dev/null; sleep 0.5
Xvfb :99 -screen 0 1600x1000x24 >"$RUN/xvfb.log" 2>&1 </dev/null &
sleep 1.5

before=$(ls /sys/class/hidraw 2>/dev/null | sort)
sudo -n rm -f "$RUN/shim.log"
(cd "$OCTAPRO_HOME" && sudo -n env PYTHONPATH="$OCTAPRO_VM_LAB" python3 scripts/uhid_shim.py \
  --report-descriptor docs/iface4_report_descriptor.bin --replay-table docs/replay_table.json \
  --log "$RUN/shim.log" --ms-timestamps >"$RUN/shim.out" 2>&1) >/dev/null 2>&1 &
node=""
for _ in $(seq 1 50); do
  after=$(ls /sys/class/hidraw 2>/dev/null | sort)
  node=$(comm -13 <(echo "$before") <(echo "$after") | head -1)
  [ -n "$node" ] && break
  sleep 0.2
done
if [ -z "$node" ]; then echo "no new hidraw node within 10 s" >&2; cat "$RUN/shim.out" >&2; exit 1; fi
sudo -n chmod 666 /dev/hidraw*
echo "hidraw node: $node" >"$RUN/hidraw.txt"

bash "$OCTAPRO_HOME/app/vm/scenarios/$name.sh"
rc=$?
echo "$rc" >"$RUN/scenario.rc"
exit $rc
