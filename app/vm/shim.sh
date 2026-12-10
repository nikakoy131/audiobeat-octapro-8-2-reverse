#!/usr/bin/env bash
# shim.sh stop|start        (runs INSIDE the guest, from scenarios)
# Stop or (re)start the uhid shim during a scenario, e.g. to unplug and replug the emulated amp.
# `start` waits for the new hidraw node and makes it world-accessible, like guest-run.sh does.
set -uo pipefail
: "${RUN:?RUN not set}" "${OCTAPRO_HOME:?}" "${OCTAPRO_VM_LAB:?}"
case "${1:-}" in
  stop)
    sudo -n pkill -f 'scripts/uhid_shim.py' 2>/dev/null
    for _ in $(seq 1 25); do pgrep -f 'scripts/uhid_shim.py' >/dev/null || exit 0; sleep 0.2; done
    exit 1 ;;
  start)
    before=$(ls /sys/class/hidraw 2>/dev/null | sort)
    (cd "$OCTAPRO_HOME" && sudo -n env PYTHONPATH="$OCTAPRO_VM_LAB" python3 scripts/uhid_shim.py \
      --report-descriptor docs/iface4_report_descriptor.bin --replay-table docs/replay_table.json \
      --log "$RUN/shim.log" --ms-timestamps >>"$RUN/shim.out" 2>&1) >/dev/null 2>&1 &
    for _ in $(seq 1 50); do
      after=$(ls /sys/class/hidraw 2>/dev/null | sort)
      node=$(comm -13 <(echo "$before") <(echo "$after") | head -1)
      [ -n "$node" ] && { sudo -n chmod 666 /dev/hidraw*; echo "hidraw node: $node" >>"$RUN/hidraw.txt"; exit 0; }
      sleep 0.2
    done
    echo "no new hidraw node within 10 s" >&2; exit 1 ;;
  *) echo "usage: shim.sh stop|start" >&2; exit 2 ;;
esac
