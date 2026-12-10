#!/usr/bin/env bash
# build.sh <engine|tauri|slint|all> — builds happen on the HOST (user-space toolchains only);
# the VM only receives the built artefacts (push-artifacts.sh) and runs them. Records each
# target's build time as a Measurement in $OCTAPRO_VM_OUT/metrics/build-times.json.
set -euo pipefail
self=$(cd "$(dirname "$0")" && pwd)/$(basename "$0")
. "$(dirname "$0")/common.sh"
cd "$OCTAPRO_REPO_ROOT"
metrics_file=$OCTAPRO_VM_OUT/metrics/build-times.json

timed() { # target, command...
  local target=$1; shift
  local t0; t0=$(date +%s.%N)
  "$@"
  local t1; t1=$(date +%s.%N)
  python3 app/vm/metrics.py "$metrics_file" "$target" build_seconds \
    "$(python3 -c "print(round($t1-$t0,1))")" s
  echo "build $target: done"
}

build_engine() { app/engine/build.sh; ONEFILE=1 app/engine/build.sh; app/vm/push-artifacts.sh; }
build_tauri() {
  [ -f app/engine/dist/octapro-engine/octapro-engine ] || build_engine
  (cd app/tauri && npm ci && npm run tauri build -- --bundles deb)
  app/vm/push-artifacts.sh
}
build_slint() {
  [ -f app/engine/dist/octapro-engine/octapro-engine ] || build_engine
  (cd app && cargo build --release -p proto-slint)
  app/vm/push-artifacts.sh
}

# Targets are filled in as the tasks land (engine: T041, tauri: T053, slint: T061).
case "${1:-}" in
  engine) timed engine build_engine ;;
  tauri)  timed tauri build_tauri ;;
  slint)  timed slint build_slint ;;
  all)    for t in engine tauri slint; do "$self" "$t"; done ;;
  *) echo "usage: build.sh engine|tauri|slint|all" >&2; exit 2 ;;
esac
