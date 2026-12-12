#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US5: source selectors, delay unit boxes and the car panel's delay values.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
pick "low source: Opt" low-source lo_select 2 || exit 1
pick "high source: USB disk" high-source hi_select 1 || exit 1
click "unit CM" unit-cm unit_cm || exit 1
type_into "CH1 delay 1.5 cm" ch1-delay delay_1 "1.5" || exit 1
click "unit IN" unit-in unit_in || exit 1
type_into "CH2 delay 0.5 inch" ch2-delay delay_2 "0.5" || exit 1
click "unit MS" unit-ms unit_ms || exit 1
type_into "CH3 delay 25 ms (clamped 20.01)" ch3-delay delay_3 "25" || exit 1
click "select marker 4" marker4 marker_4 || exit 1
snap_dump final
close_app
