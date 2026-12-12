#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US2: Save and Call dialogs (contracts/vm-harness.md "dialog-presets"); one screenshot per step.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

slot() { read -r sx sy < <(xy psbtn --slot "$3"); click_at "$1" "$2" "$sx" "$sy"; }

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
click "open Save" save-open save || exit 1
snap_dump save-seed
slot "Save as M3" save-m3 3 || exit 1
click "open Save again (M3 lit)" save-again save || exit 1
snap_dump save-lit
click "close Save" save-close dlg_save_close || exit 1
type_into "CH1 gain box -20" ch1-gain gain_box_1 "-20" || exit 1
click "open Call" call-open call || exit 1
# time the recall: click M3, then poll the dump until CH1's gain is back (SC-003: within 2 s)
read -r sx sy < <(xy psbtn --slot 3)
WAIT=0.2 "$ACT" "Call M3 (move)" - -- mousemove "$sx" "$sy" sleep 0.2
t0=$(date +%s%N)
DISPLAY=${DISPLAY:-:99} xdotool click 1
wait_text gain_box_1 "-7.0" 5 >/dev/null || { note "FAIL: CH1 gain not restored"; exit 1; }
record_time "recall click to restored gain" $(( ($(date +%s%N) - t0) / 1000000 )) 2000 || exit 1
"$ACT" "Call M3 done" call-m3
click "open Call again" call-again call || exit 1
snap_dump final
click "close Call" call-close dlg_load_close || exit 1
close_app
note "presets scenario finished"
