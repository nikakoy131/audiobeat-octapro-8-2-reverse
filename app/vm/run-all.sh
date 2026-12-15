#!/usr/bin/env bash
# run-all.sh — run every our-app scenario in order and write $OCTAPRO_VM_OUT/<run_id>/summary.md.
# A scenario is "skipped" when a host path listed in its "# requires:" header is missing.
# ref-original is run separately.
set -uo pipefail
. "$(dirname "$0")/common.sh"
vm_require
here=$OCTAPRO_REPO_ROOT/app/vm
run_id=${OCTAPRO_RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)}
export OCTAPRO_RUN_ID=$run_id
out=$OCTAPRO_VM_OUT/$run_id
mkdir -p "$out"
scenarios=(harness-selftest smoke-cli emulator-state engine-linux mixer-connect mixer-strips mixer-eq mixer-xover mixer-source-delay mixer-link mixer-keyboard mixer-curve mixer-speaker route-keyboard dropdown-geometry mixer-fidelity
           dialog-route dialog-presets dialog-bridge dialog-option dialog-eq-reset dialog-files dialogs-fidelity
           link-good link-slow-drag link-stall-recover link-drop-replay link-drop-repeat dialog-connection dialog-connection-noadapter
           conn-disconnected-no-usb conn-usb-found conn-ble-scan-list conn-ble-scan-empty conn-ble-adapter-off
           conn-ble-permission-denied conn-ble-scan-crowded conn-connect-from-combo)
fail=0
for s in "${scenarios[@]}"; do
  script=$here/scenarios/$s.sh
  result=skipped
  if [ -f "$script" ]; then
    missing=""
    for req in $(sed -n 's/^# requires: *//p' "$script"); do
      [ -e "$OCTAPRO_REPO_ROOT/$req" ] || missing=$req
    done
    if [ -z "$missing" ]; then
      "$here/run-scenario.sh" "$s" >"$out/$s.log" 2>&1 && result=pass || { result=fail; fail=1; }
    else
      result="skipped (missing $missing)"
    fi
  fi
  echo "$s: $result"
done
metrics=()
[ -f "$OCTAPRO_VM_OUT/metrics/app.json" ] && metrics=(--metrics "$OCTAPRO_VM_OUT/metrics/app.json")
python3 "$here/runsummary.py" "$out" "${scenarios[@]}" "${metrics[@]}"
cat "$out/summary.md"
exit $fail
