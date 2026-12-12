#!/usr/bin/env bash
# target: proto-web
# requires: app/target/release/octapro-tauri
# EQ-graph scenario on prototype A (Tauri + web UI) over the Linux HID layer.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/eq-common.sh"
launch_and_wait env OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE="$ENGINE" WEBKIT_DISABLE_DMABUF_RENDERER=1 \
  LIBGL_ALWAYS_SOFTWARE=1 "$OCTAPRO_HOME/app/bin/octapro-tauri" || exit 1
eq_steps; rc=$?
python3 "$OCTAPRO_HOME/app/vm/wm_close.py" "$wid"; sleep 1
exit $rc
