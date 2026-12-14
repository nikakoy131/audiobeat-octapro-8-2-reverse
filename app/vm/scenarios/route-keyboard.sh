#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 004 FR-010: route-matrix keys as the original (research.md section 9). Keys go to the
# window under the pointer, so the pointer stays on the app. Seed: output n has HL-n at 100.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
pick "low source: High Level" lo-high lo_select 0 || exit 1
click "Route on" route-on route || exit 1

# a click focuses CH2 IN-3 (grey, text selected); Up Up Down write 1, 2, 1
read -r x y < <(xy rtcell --ch 2 --col 3)
click_at "click CH2 IN-3 (focused)" focus "$x" "$y" || exit 1
keys "Up Up Down (1, 2, 1)" updown Up Up Down || exit 1
keys "Left, Right, Home, End, PageUp, PageDown do nothing" nokeys Left Right Home End Prior Next || exit 1
# Tab commits (re-sends 1) and moves to CH2 IN-4; Up writes 1. Shift+Tab is covered by vitest only:
# WebKitGTK consumes it as a GTK focus move before the page sees the key.
keys "Tab (CH2 IN-4)" tab Tab || exit 1
keys "Up (IN-4 = 1)" tab-up Up || exit 1

# the wheel over CH7 IN-4 (not focused) steps that cell: up up down -> 1, 2, 1
read -r wx wy < <(xy rtcell --ch 7 --col 4)
"$ACT" "wheel up over CH7 IN-4" wheel1 -- mousemove "$wx" "$wy" sleep 0.3 click 4 || exit 1
"$ACT" "wheel up again" wheel2 -- click 4 || exit 1
"$ACT" "wheel down" wheel3 -- click 5 || exit 1

# typing 33.7 + Return rounds to 34 (the click first re-sends CH2 IN-4 as its focus leaves); Return
# keeps the cell focused and a second Return re-sends it
route_cell "CH5 IN-1 = 33.7 (rounded to 34)" typed 5 1 "33.7" || exit 1
keys "Return again (re-sent)" return-again Return || exit 1
snap_dump final
click "Route off" route-off route || exit 1
close_app
note "route-keyboard scenario finished"
