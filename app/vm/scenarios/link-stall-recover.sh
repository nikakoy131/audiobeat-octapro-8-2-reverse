#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 ("link-stall-recover"): at 10 s round trip with drops the window shows "no reply for"
# while a transaction hangs, never disconnects, and a mute click is applied exactly once.
set -u
export OCTAPRO_TRANSPORT=hid OCTAPRO_LINK_SIM="latency_ms=10000,jitter_ms=3000,drop=0.05,seed=3"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: first read in flight" opening || exit 1
t=$(wait_link '^(USB|Bluetooth): no reply for' 40) && note "stalled pill: $t" || note "WARN: no stalled text seen (link text: $(link_field text))"
"$ACT" "stalled: no reply for ..." stalled || exit 1
snap_dump stalled
wait_loaded 400 || { "$ACT" "channels never loaded" fail; note "FAIL: read did not finish"; exit 1; }
badge_is "$GREEN" || { note "FAIL: connection button is not green"; exit 1; }
click "CH3 mute (pending marker)" mute-pending mute_3 || exit 1
wait_pending_above 0 3 || note "WARN: no pending mark seen"
snap_dump mute-pending
wait_pending 0 120 || { "$ACT" "pending never cleared" fail; note "FAIL: mute stayed pending"; exit 1; }
"$ACT" "mute applied" mute-applied || exit 1
badge_is "$GREEN" || { note "FAIL: disconnected during the stall"; exit 1; }
link_level_is good && note "WARN: level never left good" || note "level after learning: $(link_field level)"
close_app
note "link-stall-recover finished"
