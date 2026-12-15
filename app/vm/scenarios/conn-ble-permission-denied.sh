#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-ble-permission-denied", FR-018/FR-019): the permission prompt takes 12 s (the
# scan simulation waits); after seconds + 3 s the dialog shows the long-wait text, then the denial
# with the platform help (Linux wording in the guest).
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_BLE_KIND=ble-sim OCTAPRO_BLE_SIM_SCAN="permission_denied,prompt_ms=12000"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_value status '^No amp found$' 20 || note "WARN: status is '$(dump_value status)'"
pick "device box > Bluetooth..." scanning device 1 || exit 1
wait_value conn_help '^The scan is taking longer than expected\.\.\.$' 15 || { "$ACT" "no long-wait text" fail; note "FAIL: help '$(dump_value conn_help)'"; exit 1; }
"$ACT" "scan taking longer than expected" waiting || exit 1
snap_dump waiting
wait_value conn_msg '^Bluetooth access is not allowed\.$' 20 || { "$ACT" "no denial" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "denied: sentence and help" denied || exit 1
snap_dump denied
"$ACT" "Escape" - -- key Escape
"$SHIM" start || note "WARN: shim start"
close_app
note "conn-ble-permission-denied finished"
