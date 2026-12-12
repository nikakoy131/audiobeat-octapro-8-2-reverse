#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US5: the EQ reset choice (contracts/vm-harness.md "dialog-eq-reset"); one screenshot per step.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: CH1 selected" open || exit 1
type_into "CH1 band 12 gain +3" ch1-band12 gain_12 "3" || exit 1
click "RST opens the choice" rst-open rst || exit 1
click "Cancel" rst-cancel rst_cancel || exit 1
snap_dump after-cancel
click "RST opens the choice" rst-open2 rst || exit 1
click "Current" rst-current rst_current || exit 1
snap_dump after-current
click "select CH2" ch2 ch_btn_2 || exit 1
type_into "CH2 band 5 gain +2" ch2-band5 gain_5 "2" || exit 1
click "RST opens the choice" rst-open3 rst || exit 1
click "All" rst-all rst_all || exit 1
snap_dump final
close_app
note "eq-reset scenario finished"
