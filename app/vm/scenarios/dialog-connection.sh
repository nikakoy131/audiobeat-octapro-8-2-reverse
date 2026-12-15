#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 ("dialog-connection", FR-022): Option > Connection...; Bluetooth; Scan; select the
# strongest OctaPro; Show all; Connect; reopen (last used); Copy log (no full address); Forget; Escape.
# Simulated devices only (documentation addresses 00:00:5E:00:53:xx).
set -u
export OCTAPRO_TRANSPORT=ble-sim OCTAPRO_LINK_SIM="latency_ms=200,jitter_ms=50,seed=5"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
wait_loaded 40 || note "WARN: not fully loaded"
click "open Option menu" menu option || exit 1
click "Connection..." dlg-open opt_item_7 || exit 1
snap_dump dlg-open
click "Disconnect (a scan needs the link free)" disconnected conn_disconnect || exit 1
click "tick Bluetooth" tick-ble conn_ble || exit 1
click "Scan" scanning conn_scan || exit 1
for _ in $(seq 1 40); do [ "$(dump_value conn_msg)" != "" ] && break; sleep 0.5; done
"$ACT" "scan result: simulated devices" scanned || exit 1
snap_dump scanned
note "scan message: $(dump_value conn_msg)"
click "tick Show all (the other device appears dimmed)" showall conn_show_all || exit 1
snap_dump showall
click "select row 1" row1 conn_row_1 || exit 1
click "Connect" connect conn_connect || exit 1
for _ in $(seq 1 40); do case "$(dump_value conn_msg)" in Connected*) break ;; esac; sleep 0.5; done
"$ACT" "connected" connected || exit 1
snap_dump connected
note "connect message: $(dump_value conn_msg)"
"$ACT" "Escape closes the dialog" closed -- key Escape || exit 1
wait_loaded 40 || note "WARN: not loaded after the dialog's connect"
click "open Option menu" menu2 option || exit 1
click "Connection... (again)" reopen opt_item_7 || exit 1
click "Disconnect" disconnected2 conn_disconnect || exit 1
click "tick Bluetooth" tick-ble2 conn_ble || exit 1
click "Scan (last used marker)" scan2 conn_scan || exit 1
for _ in $(seq 1 40); do [ "$(dump_value conn_msg)" != "" ] && break; sleep 0.5; done
"$ACT" "rescanned: last used" rescanned || exit 1
snap_dump rescanned
click "Copy log" copy conn_copy_log || exit 1
sleep 1
snap_dump copied
note "copy message: $(dump_value conn_msg)"
note "counters line: $(dump_value conn_stats)"
if command -v xclip >/dev/null; then
  xclip -selection clipboard -o >"$RUN/clipboard.txt" 2>/dev/null || true
  [ -s "$RUN/clipboard.txt" ] && note "clipboard: $(wc -l <"$RUN/clipboard.txt") lines"
fi
"$ACT" "log copied" copied-shot || exit 1
click "Forget" forget conn_forget || exit 1
"$ACT" "Escape" - -- key Escape
close_app
note "dialog-connection finished"
