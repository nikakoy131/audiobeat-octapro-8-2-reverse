#!/usr/bin/env bash
# measure.sh <engine|proto-web|proto-slint> — run the measurement for a target in the guest and
# collect the Measurement records into $OCTAPRO_VM_OUT/metrics/<target>.json (git-ignored copy;
# the committed numbers go through report.py into the decision report).
set -euo pipefail
. "$(dirname "$0")/common.sh"
vm_require
here=$OCTAPRO_REPO_ROOT/app/vm
target=${1:?usage: measure.sh engine|proto-web|proto-slint}
mkdir -p "$OCTAPRO_VM_OUT/metrics"

measure_engine() {
  "$here/sync.sh" >/dev/null
  "$here/push-artifacts.sh"
  local out=$OCTAPRO_VM_OUT/metrics/engine-linux.json; rm -f "$out"
  for variant in dist/octapro-engine dist-onefile; do
    local bin=octapro/app/engine/$variant/octapro-engine tag=engine-linux
    [ "$variant" = dist-onefile ] && tag=engine-linux-onefile
    local dir=octapro/app/engine/$variant
    [ "$variant" = dist-onefile ] && dir=octapro/app/engine/dist-onefile
    vm_ssh "rm -f /tmp/m-$tag.json; python3 octapro/app/engine/measure.py --dir $dir \
      --out /tmp/m-$tag.json --target $tag --runs 5 --engine $bin" >&2
    vm_ssh "cat /tmp/m-$tag.json" | python3 -c "
import json,sys,pathlib
p=pathlib.Path(sys.argv[1]); cur=json.loads(p.read_text()) if p.exists() else []
p.write_text(json.dumps(cur+json.load(sys.stdin),indent=2)+'\n')" "$out"
  done
  echo "measure: engine -> $out"
}

case "$target" in
  engine) measure_engine ;;
  proto-web|proto-slint) "$here/scenarios/metrics-${target#proto-}.sh" 2>/dev/null || { echo "measure.sh $target: wired in T063" >&2; exit 1; } ;;
  *) echo "usage: measure.sh engine|proto-web|proto-slint" >&2; exit 2 ;;
esac
