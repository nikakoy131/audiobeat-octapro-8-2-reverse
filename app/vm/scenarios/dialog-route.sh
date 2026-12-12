#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US1: the route matrix (contracts/vm-harness.md "dialog-route"); one screenshot per step.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
pick "low source: High Level" lo-high lo_select 0 || exit 1
click "Route on" route-on route || exit 1
route_cell "CH3 IN-3 = 40" ch3-in3 3 3 "40" || exit 1
route_cell "CH2 BT-R = 0" ch2-btr 2 8 "0" || exit 1
route_cell "CH1 USB-L = 150 (clamped 100)" ch1-usbl 1 13 "150" || exit 1
route_cell "CH1 IN-1 = abc (reverted)" ch1-in1-abc 1 1 "abc" || exit 1
click "Route off" route-off route || exit 1
click "Route on again (read-back)" route-on2 route || exit 1
snap_dump hl
pick "low source: Low Level" lo-low lo_select 1 || exit 1
route_cell "CH9 IN-1 = 25" ch9-in1 9 1 "25" || exit 1
click "Route off" route-off2 route || exit 1
click "Route on (read-back)" route-on3 route || exit 1
snap_dump final
click "Route off" route-off3 route || exit 1
type_into "CH1 gain box -12.5 (strips still work)" ch1-gain gain_box_1 "-12.5" || exit 1
close_app
note "route scenario finished"
