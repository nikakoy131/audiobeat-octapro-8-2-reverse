#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US2: strip controls and the Main column, one screenshot per step (packets checked afterwards by
# mixer-strips.expect.json against the project's builders).
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected" open || exit 1

read -r x0 y0 < <(xy fader --ch 2 --db -5)
read -r x1 y1 < <(xy fader --ch 2 --db -20)
drag "CH2 fader drag to -20" ch2-fader "$x0" "$y0" "$x1" "$y1" || exit 1
type_into "CH2 gain box -7.5" ch2-gain gain_box_2 "-7.5" || exit 1
click "CH3 mute" ch3-mute mute_3 || exit 1
click "CH3 unmute" ch3-unmute mute_3 || exit 1
click "CH3 solo on" ch3-solo-on solo_3 || exit 1
click "CH3 solo off" ch3-solo-off solo_3 || exit 1
click "CH6 phase 180" ch6-phase phase_6 || exit 1
pick "CH5 speaker MHF" ch5-speaker spk_5 3 || exit 1
read -r mx0 my0 < <(xy fader --ch 0 --db 0)
read -r mx1 my1 < <(xy fader --ch 0 --db -30)
drag "Main fader drag" main-fader "$mx0" "$my0" "$mx1" "$my1" || exit 1
type_into "Main box 3" main-box main_box "3" || exit 1
click "Main mute on" main-mute-on main_mute || exit 1
click "Main mute off" main-mute-off main_mute || exit 1
click "CH4 select" ch4-select ch_btn_4 || exit 1
snap_dump final

close_app
note "strips scenario finished"
