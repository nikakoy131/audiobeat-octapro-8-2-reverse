#!/usr/bin/env bash
# target: proto-slint
# requires: app/target/release/proto-slint
# EQ-graph scenario on prototype B (Slint, software renderer) over the Linux HID layer.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/eq-common.sh"
launch_and_wait env OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE="$ENGINE" SLINT_BACKEND=winit-software \
  "$OCTAPRO_HOME/app/bin/octapro-slint" || exit 1
eq_steps; rc=$?
python3 "$OCTAPRO_HOME/app/vm/wm_close.py" "$wid"; sleep 1
exit $rc
