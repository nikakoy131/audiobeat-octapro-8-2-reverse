#!/usr/bin/env bash
# measure.sh <engine|app> — run the measurement for a target in the guest and
# collect the Measurement records into $OCTAPRO_VM_OUT/metrics/<target>.json (git-ignored copy;
# the committed numbers go through report.py into the decision report).
set -euo pipefail
. "$(dirname "$0")/common.sh"
vm_require
here=$OCTAPRO_REPO_ROOT/app/vm
target=${1:?usage: measure.sh engine|app}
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

measure_app() {
  local t=app out=$OCTAPRO_VM_OUT/metrics/app.json
  "$here/push-artifacts.sh"
  rm -f "$out"
  OCTAPRO_RUN_ID=${OCTAPRO_RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)} "$here/run-scenario.sh" metrics-app || true
  local d; d=$(ls -dt "$OCTAPRO_VM_OUT"/*/metrics-app | head -1)
  [ -f "$d/metrics.json" ] || { echo "measure: no metrics.json in $d" >&2; return 1; }
  cp "$d/metrics.json" "$out"
  # bundle size: the deb plus the engine directory (host-side artefacts)
  local deb eng
  deb=$(ls "$OCTAPRO_REPO_ROOT"/app/target/release/bundle/deb/*.deb 2>/dev/null | head -1 || true)
  eng=$OCTAPRO_REPO_ROOT/app/engine/dist/octapro-engine
  if [ -n "$deb" ] && [ -d "$eng" ]; then
    python3 "$here/metrics.py" "$out" "$t" bundle_bytes \
      "$(( $(stat -c %s "$deb") + $(du -sb "$eng" | cut -f1) ))" bytes
  fi
  echo "measure: $t -> $out"
}

case "$target" in
  engine) measure_engine ;;
  app) measure_app ;;
  *) echo "usage: measure.sh engine|app" >&2; exit 2 ;;
esac
