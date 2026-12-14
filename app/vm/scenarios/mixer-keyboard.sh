#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 004 FR-002/FR-005: the original's keyboard and wheel model (research.md section 2).
# Keys go to the window under the pointer (no window manager), so the pointer stays on the app.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: CH1 selected" open || exit 1

# a press on the CH1 fader handle (-7.0) focuses its gain box; Up Up Down steps 0.1 dB each
read -r x y < <(xy fader --ch 1 --db -7)
click_at "press the CH1 fader handle" f1-focus "$x" "$y" || exit 1
keys "Up Up Down (-6.9, -6.8, -6.9)" f1-keys Up Up Down || exit 1
keys "Left and Right change nothing" f1-lr Left Right || exit 1

# a click on the track below the CH5 handle steps 0.1 dB down (no jump)
read -r x y < <(xy fader --ch 5 --db -30)
click_at "CH5 fader track click" f5-track "$x" "$y" || exit 1

# the wheel over the CH3 fader steps 0.1 dB up
read -r x y < <(xy fader --ch 3 --db -30)
"$ACT" "wheel up over the CH3 fader" f3-wheel -- mousemove "$x" "$y" sleep 0.3 click 4 || exit 1

# Main fader: press the handle (+6.0), Down -> 5.9
read -r x y < <(xy fader --ch 0 --db 6)
click_at "press the Main fader handle" main-focus "$x" "$y" || exit 1
keys "Down (5.9)" main-down Down || exit 1

# HPF slider: press the handle (4000 Hz), Down -> 3999.9, wheel up -> 4000.0
read -r x y < <(xy xslider --kind hpf --hz 4000)
click_at "press the HPF slider handle" hpf-focus "$x" "$y" || exit 1
keys "Down (3999.9 Hz)" hpf-down Down || exit 1
"$ACT" "wheel up over the HPF slider" hpf-wheel -- mousemove "$x" "$y" sleep 0.3 click 4 || exit 1

# CH2 button: band 1's Q cell takes the focus; Up -> Q 1.1; Right -> band 2, Up -> Q 1.1
click "select CH2 (focus: band 1 Q cell)" ch2-select ch_btn_2 || exit 1
read -r qx qy < <(xy element q_1)
"$ACT" "pointer over the table" - -- mousemove "$qx" "$qy" sleep 0.2
keys "Up (band 1 Q 1.1)" q1-up Up || exit 1
keys "Right (band 2)" q2-sel Right || exit 1
keys "Up (band 2 Q 1.1)" q2-up Up || exit 1
click "click the band 8 Gain cell" gain8 gain_8 || exit 1
keys "Left (band 7 gain cell)" gain7 Left || exit 1
keys "Up (band 7 gain 0.1)" gain7-up Up || exit 1

# delay box of CH1: Up -> one sample (1/48 ms)
click "click the CH1 delay box" delay1 delay_1 || exit 1
keys "Up (one sample)" delay1-up Up || exit 1
snap_dump final
close_app
