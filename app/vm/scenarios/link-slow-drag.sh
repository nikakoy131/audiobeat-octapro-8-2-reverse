#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 ("link-slow-drag"): at 3 s round trip a 2 s fader drag on CH2 sends at most 3 gain
# writes (one in flight, latest value last), the controls show "pending" while they wait, the
# display follows the pointer at once and the pending marks clear when the amp has answered.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_LINK_SIM="latency_ms=3000,jitter_ms=900,seed=2"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: reading at 3 s per block" reading || exit 1
wait_loaded 150 || { "$ACT" "channels never loaded" fail; note "FAIL: read did not finish"; exit 1; }
snap_dump loaded
link_level_is good && note "level after load: good" || note "level after load: $(link_field level)"

read -r x0 y0 < <(xy fader --ch 2 --db -7)
read -r x1 y1 < <(xy fader --ch 2 --db -20)
DRAG_STEPS=20 DRAG_SLEEP=0.09 drag "CH2 fader drag to -20 (about 2 s)" dragging "$x0" "$y0" "$x1" "$y1" || exit 1
snap_dump dragging
wait_pending_above 0 3 || note "WARN: no pending mark seen right after the drag"
"$ACT" "right after the drag: controls pending" pending || exit 1
snap_dump pending
t=$(wait_text gain_box_2 "-20.0" 5) || t=$(PREFIX=1 wait_text gain_box_2 "-19" 5) || note "WARN: gain box not near -20"
note "display shows the dragged value after ${t:-?} ms"
wait_pending 0 90 || { "$ACT" "pending never cleared" fail; note "FAIL: pending marks stayed"; exit 1; }
"$ACT" "settled: nothing pending" settled || exit 1
snap_dump settled
close_app
note "link-slow-drag finished"
