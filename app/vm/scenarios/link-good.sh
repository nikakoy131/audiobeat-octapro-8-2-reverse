#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 (contracts/vm-harness.md "link-good"): over the simulated Bluetooth link at 0.4 s the
# window opens, reads master then CH1..10 progressively, and the indicator says "good link ...
# (simulated)". ble-sim packets come from the engine link log (engine-link.log).
set -u
export OCTAPRO_TRANSPORT=ble-sim OCTAPRO_LINK_SIM="latency_ms=400,jitter_ms=100,seed=1"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: reading channels" reading || exit 1
snap_dump reading
wait_loaded 60 || { "$ACT" "channels never loaded" fail; note "FAIL: progressive read did not finish"; exit 1; }
t=$(wait_link '^Bluetooth: good link .*\(simulated\)$' 20) || { "$ACT" "no good link text" fail; note "FAIL: link text is '$(link_field text)'"; exit 1; }
note "indicator: $t"
link_level_is good || { note "FAIL: level is $(link_field level)"; exit 1; }
"$ACT" "loaded: good link (simulated)" loaded || exit 1
snap_dump loaded
sleep 4  # the heartbeat runs: still good, no keepalive over Bluetooth
link_level_is good || { note "FAIL: level fell to $(link_field level)"; exit 1; }
close_app
note "link-good finished"
