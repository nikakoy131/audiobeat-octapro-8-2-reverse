#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-disconnected-no-usb", FR-001..FR-005): no amplifier plugged in. The button
# stays red `Connect` (quiet USB search, never `Connecting...`), the status says `No amp found`,
# the device box says `No USB` and lists `USB (none found)` (disabled) and `Bluetooth...`.
set -u
export OCTAPRO_TRANSPORT=hid
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
WAIT_GREEN=0 launch_app || exit 1
wait_dump 20 || note "WARN: no layout dump after 20 s"
wait_value status '^No amp found$' 20 || { "$ACT" "no status" fail; note "FAIL: status is '$(dump_value status)'"; exit 1; }
"$ACT" "no amp: red Connect, No amp found, No USB" searching || exit 1
snap_dump searching
# six seconds of quiet searching: every sample says Connect / searching, never Connecting...
bad=0
for _ in $(seq 1 12); do
  [ "$(dump_value connect)" = "Connect" ] && [ "$(dump_field states connect)" = "searching" ] || { bad=1; note "FAIL: button '$(dump_value connect)' state '$(dump_field states connect)'"; }
  sleep 0.5
done
[ "$bad" = 0 ] || exit 1
click "open the device box" combo device || exit 1
snap_dump combo
"$ACT" "Escape closes the list" - -- key Escape
"$SHIM" start || note "WARN: shim start"
close_app
note "conn-disconnected-no-usb finished"
