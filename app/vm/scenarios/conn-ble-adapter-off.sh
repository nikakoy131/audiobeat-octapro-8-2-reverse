#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-ble-adapter-off", FR-018/FR-020): the adapter is off: a sentence and the
# platform help (Linux wording in the guest), never a raw error name.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_BLE_KIND=ble-sim OCTAPRO_BLE_SIM_SCAN=adapter_off
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_value status '^No amp found$' 20 || note "WARN: status is '$(dump_value status)'"
pick "device box > Bluetooth..." scanning device 1 || exit 1
wait_value conn_msg '^Bluetooth is off\.$' 20 || { "$ACT" "no result" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "adapter off: sentence and help" off || exit 1
snap_dump off
"$ACT" "Escape" - -- key Escape
"$SHIM" start || note "WARN: shim start"
close_app
note "conn-ble-adapter-off finished"
