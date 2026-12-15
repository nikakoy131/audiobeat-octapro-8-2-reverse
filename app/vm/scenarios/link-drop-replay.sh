#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 007 ("link-drop-replay", FR-014/FR-029): the simulated link is lost at 40 s. A click
# that lands right after the loss is kept waiting, the window shows "reconnecting", every channel is
# marked unloaded until it is read again, and after the reconnect's full re-read the click is sent
# once. ble-sim packets come from the engine link log.
set -u
CONNECT_MS=3000 DROP_AT=40
export OCTAPRO_TRANSPORT=ble-sim OCTAPRO_LINK_SIM="latency_ms=400,connect_ms=$CONNECT_MS,disconnect_at=$DROP_AT,seed=4"
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

# drop_ms : engine clock (UTC ms of day) of the simulated loss of the newest connection
drop_ms() {
  python3 - "$RUN/engine-link.log" "$CONNECT_MS" "$DROP_AT" <<'PY'
import re, sys
last = None
for line in open(sys.argv[1]):
    m = re.match(r"(\d\d):(\d\d):(\d\d)\.(\d+) session open", line)
    if m:
        h, mi, s, ms = m.groups()
        last = ((int(h) * 60 + int(mi)) * 60 + int(s)) * 1000 + int(ms.ljust(3, "0")[:3])
print(last - int(sys.argv[2]) + int(float(sys.argv[3]) * 1000))
PY
}
now_ms() { python3 -c 'import time; print(int(time.time() * 1000) % 86400000)'; }

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
wait_loaded 60 || { note "FAIL: first read did not finish"; exit 1; }
"$ACT" "loaded" loaded || exit 1
snap_dump loaded
target=$(( $(drop_ms) + 600 ))
wait_ms=$(( target - $(now_ms) ))
note "waiting ${wait_ms} ms for the loss"
[ "$wait_ms" -gt 0 ] && sleep "$(python3 -c "print($wait_ms / 1000)")"
click "CH3 mute right after the loss" mute-after-loss mute_3 || exit 1
t=$(wait_link 'reconnecting' 15) || { "$ACT" "never reconnecting" fail; note "FAIL: no reconnecting text ('$(link_field text)')"; exit 1; }
note "indicator: $t"
snap_dump reconnecting
"$ACT" "reconnecting: values marked until re-read" reconnecting || exit 1
n=$(dump_unloaded); note "unloaded controls while reconnecting: $n"
[ "${n:-0}" -gt 0 ] || { note "FAIL: nothing marked unloaded after the loss"; exit 1; }
wait_link '^Bluetooth: (good|slow) link' 40 >/dev/null || { note "FAIL: no reconnect (link text '$(link_field text)')"; exit 1; }
wait_loaded 40 || { note "FAIL: no re-read after the reconnect"; exit 1; }
wait_pending 0 40 || { note "FAIL: the waiting click was never applied"; exit 1; }
"$ACT" "reconnected, re-read, click replayed" replayed || exit 1
snap_dump replayed
close_app
note "link-drop-replay finished"
