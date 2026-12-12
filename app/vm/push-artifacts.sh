#!/usr/bin/env bash
# push-artifacts.sh — copy host-built artefacts into the guest (tar over ssh; the guest has no
# toolchains). Layout in the guest: ~/octapro/app/engine/dist/octapro-engine/, and
# ~/octapro/app/bin/ for the prototype binaries (octapro-tauri, octapro-slint) if built.
set -euo pipefail
. "$(dirname "$0")/common.sh"
vm_require
cd "$OCTAPRO_REPO_ROOT"
pushed=0
if [ -d app/engine/dist/octapro-engine ]; then
  tar -cf - -C app/engine dist/octapro-engine \
    | vm_ssh 'mkdir -p octapro/app/engine && rm -rf octapro/app/engine/dist && tar -xf - -C octapro/app/engine'
  echo "push-artifacts: engine"; pushed=1
fi
if [ -f app/engine/dist-onefile/octapro-engine ]; then
  tar -cf - -C app/engine dist-onefile \
    | vm_ssh 'mkdir -p octapro/app/engine && rm -rf octapro/app/engine/dist-onefile && tar -xf - -C octapro/app/engine'
  echo "push-artifacts: engine (one-file)"
fi
stage=$(mktemp -d); trap 'rm -rf "$stage"' EXIT
for pair in "app/target/release/octapro-tauri:octapro-tauri" "app/target/release/proto-slint:octapro-slint"; do
  src=${pair%%:*}; dst=${pair##*:}
  [ -f "$src" ] && { cp "$src" "$stage/$dst"; pushed=1; echo "push-artifacts: $dst"; }
done
if [ -n "$(ls -A "$stage")" ]; then
  tar -cf - -C "$stage" . | vm_ssh 'mkdir -p octapro/app/bin && tar -xf - -C octapro/app/bin'
fi
[ "$pushed" = 1 ] || echo "push-artifacts: nothing built yet"
