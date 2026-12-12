#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US4: option menu, sensitivity, noise gate, versions (contracts/vm-harness.md "dialog-option").
# Factory Reset is clicked on purpose: it must do nothing (no packet). One screenshot per step.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
click "open Option menu" menu-open option || exit 1
click "hover Language" menu-language opt_item_1 || exit 1
click "click Ukrainian (disabled)" menu-ukrainian opt_lang_2 || exit 1
click "click Factory Reset (disabled)" menu-factory opt_item_2 || exit 1
"$ACT" "Escape closes the menu" menu-escape -- key Escape || exit 1
click "open Option menu" menu-open2 option || exit 1
click "Sensitivity" sens-open opt_item_3 || exit 1
click "tick 20V" sens-20 sens_box_2 || exit 1
click "tick 36V" sens-36 sens_box_3 || exit 1
click "close Sensitivity" sens-close dlg_sensitivity_close || exit 1
click "open Option menu" menu-open3 option || exit 1
click "Noise gate" gate-open opt_item_4 || exit 1
click "Get" gate-get ng_get || exit 1
type_into "field -80 (Enter sets)" gate-set ng_field "-80" || exit 1
type_into "field x (Enter reverts)" gate-invalid ng_field "x" || exit 1
click "ON/OFF" gate-off ng_onoff || exit 1
click "close Noise gate" gate-close dlg_noise_gate_close || exit 1
click "open Option menu" menu-open4 option || exit 1
click "Noise gate (reopened)" gate-reopen opt_item_4 || exit 1
snap_dump gate-reopened
click "Get" gate-get2 ng_get || exit 1
click "close Noise gate" gate-close2 dlg_noise_gate_close || exit 1
click "open Option menu" menu-open5 option || exit 1
click "Firmware Version" fw-open opt_item_5 || exit 1
snap_dump fw
click "close Firmware Version" fw-close dlg_fw_version_close || exit 1
click "open Option menu" menu-open6 option || exit 1
click "Software Version" sw-open opt_item_6 || exit 1
snap_dump sw
click "close Software Version" sw-close dlg_sw_version_close || exit 1
close_app
note "option scenario finished"
