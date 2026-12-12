#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US7: the window as the original shows it, twice: disconnected (engine, no emulated amp) and
# connected with CH1 and band 1 selected. Each time the layout dump is kept; check_packets.py then
# compares it with the reference rectangles and, when the reference screenshots exist locally,
# writes side-by-side and blend images (local-only, never committed).
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_dump 10 || note "WARN: no dump"
sleep 2
xdotool mousemove 1350 800
"$ACT" "disconnected: no amp" disconnected || exit 1
snap_dump disconnected

"$SHIM" start || { note "FAIL: shim start"; exit 1; }
wait_badge "$GREEN" 25 >/dev/null || { "$ACT" "button not green" fail; note "FAIL: no connection"; exit 1; }
sleep 2
xdotool mousemove 1350 800
"$ACT" "connected: CH1 and band 1 selected" connected || exit 1
snap_dump connected
close_app
