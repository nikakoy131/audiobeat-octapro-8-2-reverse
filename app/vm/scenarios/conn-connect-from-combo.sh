#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-connect-from-combo", FR-006..FR-011): from a USB-less start, device box >
# `Bluetooth...` > Connect (row 1 pre-selected) connects over the simulated Bluetooth link; the
# window shows `Connected` and `BT OctaPro`. After a restart without OCTAPRO_TRANSPORT (saved
# Bluetooth amp, bounded start policy) the app connects to it by itself.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_BLE_KIND=ble-sim
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_value status '^No amp found$' 20 || note "WARN: status is '$(dump_value status)'"
pick "device box > Bluetooth..." scanning device 1 || exit 1
wait_value conn_msg '^Found 2 amplifiers, 1 other device nearby$' 20 || { "$ACT" "no result" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "scanned: row 1 pre-selected" scanned || exit 1
snap_dump scanned
click "Connect" connect conn_connect || exit 1
wait_value conn_msg '^Connected to AB OctaPro BLE$' 30 || { "$ACT" "not connected" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "dialog: connected" dlgconnected || exit 1
snap_dump dialog
"$ACT" "Escape closes the dialog" - -- key Escape
wait_value connect '^Connected$' 30 || { "$ACT" "button not connected" fail; note "FAIL: button '$(dump_value connect)'"; exit 1; }
wait_loaded 60 || note "WARN: not fully loaded"
click "open the device box" combo device || exit 1
snap_dump connected
"$ACT" "Escape closes the list" - -- key Escape
close_app

# the guest configuration holds documentation addresses only
cfg=$(ls ~/.config/octapro/*.json 2>/dev/null | head -1)
if [ -n "$cfg" ]; then
  bad=$(grep -oiE '([0-9a-f]{2}:){5}[0-9a-f]{2}' "$cfg" | grep -viE '^00:00:5e:00:53:' | wc -l)
  [ "$bad" = 0 ] || { note "FAIL: $cfg holds a non-documentation address"; exit 1; }
  note "config holds documentation addresses only"
else
  note "WARN: no config file found under ~/.config/octapro"
fi

# restart without OCTAPRO_TRANSPORT: the saved Bluetooth amp is connected to by itself
OCTAPRO_TRANSPORT= WAIT_GREEN=0 launch_app || exit 1
wait_value connect '^Connecting\.\.\.$' 5 && "$ACT" "restart: connecting to the saved amp" restart-connecting
wait_value connect '^Connected$' 40 || { "$ACT" "no auto connect" fail; note "FAIL: button '$(dump_value connect)' status '$(dump_value status)'"; exit 1; }
wait_value device '^BT OctaPro$' 5 || note "WARN: device '$(dump_value device)'"
"$ACT" "restart: connected to the saved amp" restarted || exit 1
snap_dump restarted
close_app
"$SHIM" start || note "WARN: shim start"
note "conn-connect-from-combo finished"
