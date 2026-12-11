#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US1: the mixer window opens connected and populated, goes red when the emulated amp is unplugged
# (inputs are ignored), comes back green and re-read when it is plugged in again, the button
# disconnects (no retry for 5 s) and connects, closing the window leaves no engine process.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: connected and populated" open || exit 1
snap_dump connected

"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
t=$(wait_badge "$RED" 12) || { "$ACT" "button not red" fail; note "FAIL: button not red after unplug"; exit 1; }
note "button red after $t s"
"$ACT" "amp unplugged: button red" unplugged || exit 1
read -r fx fy < <(xy fader --ch 2 --db -20)
click_at "click a fader while disconnected (ignored)" ignored "$fx" "$fy" || exit 1
badge_is "$RED" || { note "FAIL: button not red after the ignored click"; exit 1; }

"$SHIM" start || { note "FAIL: shim start"; exit 1; }
t=$(wait_badge "$GREEN" 20) || { "$ACT" "button not green again" fail; note "FAIL: no reconnect"; exit 1; }
note "button green again after $t s"
wait_dump 5; sleep 1
"$ACT" "amp plugged in: green, values re-read" replugged || exit 1
snap_dump reconnected

click "click the button: disconnect" disconnected connect || exit 1
wait_badge "$RED" 5 >/dev/null || { note "FAIL: button not red after the click"; exit 1; }
sleep 5
badge_is "$RED" || { "$ACT" "reconnected by itself" fail; note "FAIL: reconnected although the user disconnected"; exit 1; }
"$ACT" "5 s later: still disconnected (no retry)" still-red || exit 1

click "click the button: connect" connected-again connect || exit 1
t=$(wait_badge "$GREEN" 15) || { "$ACT" "button not green" fail; note "FAIL: not green after the click"; exit 1; }
note "button green after the click, $t s"
sleep 1

close_app
if pgrep -f 'dist/octapro-engine/octapro-engine' >/dev/null; then
  ps -eo pid,ppid,stat,etimes,cmd | grep -E "octapro|Xvfb" | grep -v grep >"$RUN/ps-after-close.txt"
  xdotool search --name '^OctaPro' >"$RUN/windows-after-close.txt" 2>&1
  note "FAIL: engine still running after close"; kill "$APP" 2>/dev/null; exit 1
fi
note "no engine process after window close"
"$ACT" "window closed: no engine process" closed || exit 1
