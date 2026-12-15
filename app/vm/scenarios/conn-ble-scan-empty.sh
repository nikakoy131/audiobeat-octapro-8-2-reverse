#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-ble-scan-empty"): a scan that finds nothing says so and tells what to check.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_BLE_KIND=ble-sim OCTAPRO_BLE_SIM_SCAN=empty
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_value status '^No amp found$' 20 || note "WARN: status is '$(dump_value status)'"
pick "device box > Bluetooth..." scanning device 1 || exit 1
wait_value conn_msg '^No devices found$' 20 || { "$ACT" "no result" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "empty scan: help text" empty || exit 1
snap_dump empty
"$ACT" "Escape" - -- key Escape
"$SHIM" start || note "WARN: shim start"
close_app
note "conn-ble-scan-empty finished"
