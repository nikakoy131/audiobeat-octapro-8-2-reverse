#!/usr/bin/env bash
# run-scenario.sh <name> [--keep] — run app/vm/scenarios/<name>.sh in the VM on Xvfb with a
# fresh uhid shim; copy results to $OCTAPRO_VM_OUT/<run_id>/<name>/ (ref-original: to
# $OCTAPRO_VM_OUT/ui-reference/<run_id>/). Exit 2 when the VM is down.
set -uo pipefail
. "$(dirname "$0")/common.sh"
name=${1:?usage: run-scenario.sh <name> [--keep]}; keep=0; [ "${2:-}" = "--keep" ] && keep=1
vm_require
here=$OCTAPRO_REPO_ROOT/app/vm
[ -f "$here/scenarios/$name.sh" ] || { echo "no such scenario: $name" >&2; exit 2; }
run_id=${OCTAPRO_RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)}
case "$name" in ref-original|ref-delay-map|ref-dialogs) ref=1 ;; *) ref=0 ;; esac
if [ "$ref" = 1 ]; then dest=$OCTAPRO_VM_OUT/ui-reference/$run_id
else dest=$OCTAPRO_VM_OUT/$run_id/$name; fi
mkdir -p "$dest"
"$here/sync.sh" >/dev/null
vm_ssh "KEEP=$keep bash ~/octapro/app/vm/guest-run.sh $name $run_id" 2>&1 | tee "$dest/run.log"
rc=${PIPESTATUS[0]}
vm_ssh "tar -C ~/run/$run_id/$name -cf - ." | tar -xf - -C "$dest"
python3 "$here/mksummary.py" "$dest" "$run_id" "$name" "$rc" "$(sed -n 's/^# target: *//p' "$here/scenarios/$name.sh" | head -1)"
expect=$here/scenarios/$name.expect.json
[ -f "$expect" ] || expect=$here/scenarios/${name%%-*}.expect.json
if [ -f "$expect" ]; then
  (cd "$OCTAPRO_REPO_ROOT" && uv run --quiet python "$here/check_packets.py" "$dest" "$expect") || rc=1
fi
"$here/assert_untracked.sh" >/dev/null || rc=1
result=$(python3 -c "import json,sys;print(json.load(open('$dest/summary.json'))['result'])")
[ "$result" = pass ] || rc=1
[ "$rc" = 0 ] || result=fail
echo "scenario $name: $result (run_id $run_id) -> $dest"
exit $rc
