#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 ("dialog-connection-noadapter"): the real Bluetooth transport in a guest without an
# adapter: Scan answers with the "Bluetooth is off." / "No Bluetooth adapter found." / "not available" sentence and the app
# stays responsive (the USB session keeps running).
set -u
export OCTAPRO_TRANSPORT=hid
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected over USB" open || exit 1
click "open Option menu" menu option || exit 1
click "Connection..." dlg-open opt_item_7 || exit 1
click "tick Bluetooth" tick-ble conn_ble || exit 1
click "Scan" scanning conn_scan || exit 1
for _ in $(seq 1 40); do [ "$(dump_value conn_msg)" != "" ] && break; sleep 0.5; done
"$ACT" "scan answered without an adapter" noadapter || exit 1
snap_dump noadapter
note "scan message: $(dump_value conn_msg)"
"$ACT" "Escape" - -- key Escape
click "CH2 mute (the app still answers)" mute2 mute_2 || exit 1
"$ACT" "responsive" responsive || exit 1
close_app
note "dialog-connection-noadapter finished"
