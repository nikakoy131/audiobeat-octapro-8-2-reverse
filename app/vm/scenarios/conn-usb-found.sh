#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 009 ("conn-usb-found"): the emulated amp is plugged in. Green `Connected`, device box
# `USB1`; a click on the button disconnects (`Connect`, `Disconnected`), the next click connects again.
set -u
export OCTAPRO_TRANSPORT=hid
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

reset_saved_config
launch_app || exit 1
wait_loaded 40 || note "WARN: not fully loaded"
"$ACT" "connected over USB: USB1" connected || exit 1
snap_dump connected
click "open the device box" combo device || exit 1
snap_dump combo
"$ACT" "Escape closes the list" - -- key Escape
click "click the button: disconnect" disconnected connect || exit 1
wait_value connect '^Connect$' 5 || { note "FAIL: button '$(dump_value connect)'"; exit 1; }
snap_dump disconnected
sleep 3
[ "$(dump_value connect)" = "Connect" ] || { "$ACT" "reconnected by itself" fail; note "FAIL: reconnected although the user disconnected"; exit 1; }
click "click the button: connect again" reconnected connect || exit 1
wait_value connect '^Connected$' 15 || { "$ACT" "not connected" fail; note "FAIL: button '$(dump_value connect)'"; exit 1; }
snap_dump reconnected
close_app
note "conn-usb-found finished"
