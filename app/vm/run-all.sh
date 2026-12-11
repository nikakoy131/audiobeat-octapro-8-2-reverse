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
scenarios=(harness-selftest smoke-cli emulator-state engine-linux mixer-connect mixer-strips mixer-eq mixer-xover mixer-source-delay mixer-link)
fail=0
{
  echo "# Scenario run $run_id"
  echo
  echo "| scenario | result | screenshots |"
  echo "|---|---|---|"
} >"$out/summary.md"
for s in "${scenarios[@]}"; do
  script=$here/scenarios/$s.sh
  result=skipped; shots=""
  if [ -f "$script" ]; then
    missing=""
    for req in $(sed -n 's/^# requires: *//p' "$script"); do
      [ -e "$OCTAPRO_REPO_ROOT/$req" ] || missing=$req
    done
    if [ -z "$missing" ]; then
      "$here/run-scenario.sh" "$s" >"$out/$s.log" 2>&1 && result=pass || { result=fail; fail=1; }
      shots=$(cd "$out/$s" 2>/dev/null && ls ./*.png 2>/dev/null | grep -v termwin | tr '\n' ' ' || true)
    else
      result="skipped (missing $missing)"
    fi
  fi
  echo "| $s | $result | ${shots:-none} |" >>"$out/summary.md"
done
echo >>"$out/summary.md"
echo "Screenshots are under $out/<scenario>/ (git-ignored, local only)." >>"$out/summary.md"
cat "$out/summary.md"
exit $fail
