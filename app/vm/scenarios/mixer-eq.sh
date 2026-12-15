#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US3: the EQ workflow on CH1 and CH5 (graph drag, arrow handles, wheel, table, slider, Pass, RST,
# overlay). The emulator's bands: 50 Hz (5), 100 Hz (8), 250 Hz (12), 1600 Hz (20), all 0 dB, Q 1.0.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"
CURVE=$OCTAPRO_HOME/app/vm/curvecheck.py

drag_band() { # label shot freq gain freq2 gain2
  read -r x0 y0 < <(xy point --freq "$3" --gain "$4")
  read -r x1 y1 < <(xy point --freq "$5" --gain "$6")
  drag "$1" "$2" "$x0" "$y0" "$x1" "$y1"
}

launch_app || exit 1
"$ACT" "open: CH1 graph drawn" open || exit 1
# CH1 has a 4 kHz LR24 high-pass (about -7.9 dB there in the original's drawing model) and band 24
# at -2.1 dB: the curve sits near -11 dB
if d=$(python3 "$CURVE" "$RUN"/*-open.png --freq 4000 --db -11.2 --tol-db 1.5 --color '#f2c230'); then
  note "curve at 4 kHz on CH1 reads $d dB"
else
  note "FAIL: curve at 4 kHz on CH1 reads $d dB, expected about -11"; exit 1
fi

read -r px py < <(xy point --freq 250 --gain 0)
click_at "select band 12" select12 "$px" "$py" || exit 1
drag_band "drag band 12 up 3 dB" drag12 250 0 250 3 || exit 1
read -r ax ay < <(xy arrow --freq 250 --gain 3 --q 1.0 --side right)
click_at "right arrow: Q 1.1" arrow1 "$ax" "$ay" || exit 1
read -r ax ay < <(xy arrow --freq 250 --gain 3 --q 1.1 --side right)
click_at "right arrow: Q 1.2" arrow2 "$ax" "$ay" || exit 1
read -r px py < <(xy point --freq 250 --gain 3)
"$ACT" "wheel x3 over the plot (ignored like the original)" wheel12 -- mousemove "$px" "$py" sleep 0.2 click 4 sleep 0.3 click 4 sleep 0.3 click 4 || exit 1

type_into "table Gain band 5: 15 (clamped 12)" table-gain5 gain_5 "15" || exit 1
type_into "table Freq band 20: 2000" table-freq20 freq_20 "2000" || exit 1
read -r sx0 sy0 < <(xy slider --band 8 --db 0)
read -r sx1 sy1 < <(xy slider --band 8 --db -6)
drag "slider band 8 to -6 dB" slider8 "$sx0" "$sy0" "$sx1" "$sy1" || exit 1
click "Pass on" pass-on pass || exit 1
click "Pass off" pass-off pass || exit 1
click "RST opens the choice" rst rst || exit 1
click "choose Current" rst-current rst_current || exit 1
click "tick CH3 in the graph list (overlay)" overlay ch_list_3 || exit 1
click "select CH5" ch5 ch_btn_5 || exit 1
sleep 1
drag_band "drag CH5 band 8 down 6 dB" ch5-band8 100 0 100 -6 || exit 1
drag_band "drag CH5 band 12 up 3 dB" ch5-band12 250 0 250 3 || exit 1
snap_dump final

before=$(ls "$RUN"/*-ch5-band8.png | head -1); after=$(ls "$RUN"/*-ch5-band12.png | head -1)
if d=$(python3 "$CURVE" "$after" --before "$before" --freq 250 --by 2.9 --tol-db 1.0 --color '#a65ee0'); then
  note "CH5 curve at 250 Hz moved by $d dB after the +3 dB drag"
else
  note "FAIL: CH5 curve at 250 Hz moved by $d dB, expected about +2.9"; close_app; exit 1
fi
close_app
