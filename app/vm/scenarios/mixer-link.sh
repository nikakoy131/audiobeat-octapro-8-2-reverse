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
snap_dump final
close_app
