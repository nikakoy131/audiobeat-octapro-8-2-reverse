#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US3: the bridge dialog (contracts/vm-harness.md "dialog-bridge"); one screenshot per step.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: CH1 selected" open || exit 1
click "tick CH2 link" tick2 link_2 || exit 1
click "open Bridge" bridge-open bridge || exit 1
click "tick box" bridge-ticked br_box || exit 1
click "Cancel" bridge-cancel br_cancel || exit 1
click "open Bridge again" bridge-open2 bridge || exit 1
click "tick box" bridge-ticked2 br_box || exit 1
click "OK" bridge-ok br_ok || exit 1
snap_dump after-bridge
click "open Bridge (box ticked)" bridge-open3 bridge || exit 1
snap_dump reopened
click "OK unchanged" bridge-ok-same br_ok || exit 1
click "open Bridge" bridge-open4 bridge || exit 1
click "untick box" bridge-unticked br_box || exit 1
click "OK" bridge-ok2 br_ok || exit 1
snap_dump final
close_app
note "bridge scenario finished"
