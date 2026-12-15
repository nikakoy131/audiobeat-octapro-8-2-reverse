#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US6: link checkboxes around the selected channel CH1 (research.md C10).
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: CH1 selected" open || exit 1
click "tick CH2" tick2 link_2 || exit 1
click "tick CH3" tick3 link_3 || exit 1
click "CH1 phase toggle" phase1 phase_1 || exit 1
click "untick CH3" untick3 link_3 || exit 1
click "untick CH2" untick2 link_2 || exit 1
click "select CH4" ch4 ch_btn_4 || exit 1
click "tick CH5 (CH4 is the leader)" tick5 link_5 || exit 1
click "tick CH1 (CH2 stays free)" tick1 link_1 || exit 1
read -r fx0 fy0 < <(xy fader --ch 4 --db -5)
read -r fx1 fy1 < <(xy fader --ch 4 --db -2)
drag "linked gain drag on CH4 (CMD 0x2c)" linked-gain "$fx0" "$fy0" "$fx1" "$fy1" || exit 1
click "untick the own box CH4 (dissolves the group)" untick4 link_4 || exit 1
snap_dump final
close_app
