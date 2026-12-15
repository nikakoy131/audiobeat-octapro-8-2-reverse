#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-ble-scan-crowded", owner field report R8b): one amplifier, a pair of
# headphones and eight unnamed advertisers (plus duplicate advertisements). By default only the
# amplifier is listed; Show all adds the rest in a stable order without duplicates; the message
# ends with the visible range; the wheel scrolls; a rescan keeps the order and the selection.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_BLE_KIND=ble-sim OCTAPRO_BLE_SIM_SCAN=crowded
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

rows_of() { python3 - "$1" <<'PY'
import json, sys
v = json.load(open(sys.argv[1])).get("values", {})
print("|".join(v.get(f"conn_row_{i}", "") for i in range(1, 7)))
PY
}

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_value status '^No amp found$' 20 || note "WARN: status is '$(dump_value status)'"
pick "device box > Bluetooth..." scanning device 1 || exit 1
wait_value conn_msg '^Found 1 amplifier, 9 other devices nearby$' 20 || { "$ACT" "no result" fail; note "FAIL: message '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "crowded: only the amplifier is listed" crowded || exit 1
snap_dump crowded
click "tick Show all" showall conn_show_all || exit 1
wait_value conn_msg '\(1-6 of 10\)$' 5 || { note "FAIL: no range in '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "Show all: headphones and unnamed devices" showall2 || exit 1
snap_dump showall
click "select row 3" row3 conn_row_3 || exit 1
snap_dump selected
read -r wx wy < <(xy element conn_row_3)
"$ACT" "wheel down over the rows" scrolled -- mousemove "$wx" "$wy" sleep 0.2 click 5 sleep 0.2 click 5 sleep 0.2 click 5
snap_dump scrolled
click "Scan again" rescan conn_scan || exit 1
sleep 1
wait_value conn_msg '\(1-6 of 10\)$' 20 || { note "FAIL: no range after the rescan: '$(dump_value conn_msg)'"; exit 1; }
"$ACT" "rescanned: same order, same selection" rescanned || exit 1
snap_dump rescanned
[ "$(rows_of "$RUN/dump-showall.json")" = "$(rows_of "$RUN/dump-rescanned.json")" ] || { note "FAIL: row order changed after the rescan"; exit 1; }
note "rows: $(rows_of "$RUN/dump-showall.json")"
"$ACT" "Escape" - -- key Escape
"$SHIM" start || note "WARN: shim start"
close_app
note "conn-ble-scan-crowded finished"
