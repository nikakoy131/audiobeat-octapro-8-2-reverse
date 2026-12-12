#!/usr/bin/env bash
# sync.sh — copy the working tree into ~/octapro in the guest (tar over ssh; the guest has no
# rsync and no toolchains). Excludes VCS data, virtualenvs, vendor, build output and run output.
# Idempotent (extracts over the previous copy). Built artefacts are pushed by push-artifacts.sh.
set -euo pipefail
. "$(dirname "$0")/common.sh"
vm_require
tar -C "$OCTAPRO_REPO_ROOT" -cf - \
  --exclude=.git --exclude=.venv --exclude=vendor --exclude=node_modules \
  --exclude=app/target --exclude=app/vm/out --exclude=__pycache__ \
  --exclude=.mypy_cache --exclude=.ruff_cache --exclude=app/engine/build \
  --exclude=app/engine/dist --exclude=app/engine/dist-onefile --exclude=app/tauri/dist \
  --exclude=usb1.pcapng --exclude=usb2.pcapng --exclude=uv.lock . \
  | vm_ssh 'mkdir -p octapro && tar -xf - -C octapro'
echo "sync: done"
