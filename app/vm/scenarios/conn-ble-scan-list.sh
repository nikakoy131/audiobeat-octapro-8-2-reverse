#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-ble-scan-list", FR-012..FR-017): the device box's `Bluetooth...` opens the
# Connection dialog and scans at once (simulated devices). 2 amplifiers + 1 other device: the
# message counts them, the other device is hidden until `Show all` is ticked, then listed dimmed.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_BLE_KIND=ble-sim OCTAPRO_BLE_SIM_SCAN="list,prompt_ms=2500"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_value status '^No amp found$' 20 || note "WARN: status is '$(dump_value status)'"
pick "device box > Bluetooth..." scanning device 1 || exit 1
wait_value conn_help '^Scanning for Bluetooth devices\.\.\. [0-9]+ s$' 5 || note "WARN: no scanning text: '$(dump_value conn_help)'"
snap_dump scanning
wait_value conn_msg '^Found 2 amplifiers, 1 other device nearby$' 20 || { "$ACT" "no result" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "result: two amplifiers, the other device hidden" result || exit 1
snap_dump result
click "tick Show all" showall conn_show_all || exit 1
sleep 0.5
"$ACT" "Show all: the other device listed dimmed" showall2 || exit 1
snap_dump showall
"$ACT" "Escape" - -- key Escape
"$SHIM" start || note "WARN: shim start"
close_app
note "conn-ble-scan-list finished"
