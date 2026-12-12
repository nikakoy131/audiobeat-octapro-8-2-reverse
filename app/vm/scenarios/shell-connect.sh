#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# The Tauri shell with the frozen engine over the Linux HID layer: badge green when connected,
# red when the emulated amp is unplugged, green again after replug, engine killed -> restarted
# once and green, window closed -> no engine process left.
set -u
. "$OCTAPRO_HOME/app/vm/guest-lib.sh"
BIN=$OCTAPRO_HOME/app/bin/octapro-tauri
ENGINE=$OCTAPRO_HOME/app/engine/dist/octapro-engine/octapro-engine
SHIM=$OCTAPRO_HOME/app/vm/shim.sh

env OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE="$ENGINE" WEBKIT_DISABLE_DMABUF_RENDERER=1 \
  LIBGL_ALWAYS_SOFTWARE=1 "$BIN" >"$RUN/app.log" 2>&1 &
APP=$!
wid=$(wait_window 'OctaPro \(prototype' 15) || { note "FAIL: no window"; exit 1; }
xdotool windowmove "$wid" 0 0 2>/dev/null
t=$(wait_badge "$GREEN" 3) || { "$ACT" "badge not green" fail; note "FAIL: badge not green within 3 s"; exit 1; }
note "badge green after $t s"
"$ACT" "connected: badge green" green || exit 1

"$SHIM" stop || { note "FAIL: shim stop"; exit 1; }
t=$(wait_badge "$RED" 10) || { "$ACT" "badge not red" fail; note "FAIL: badge not red after unplug"; exit 1; }
note "badge red after $t s"
"$ACT" "amp unplugged: badge red" red || exit 1

"$SHIM" start || { note "FAIL: shim start"; exit 1; }
t=$(wait_badge "$GREEN" 15) || { "$ACT" "badge not green again" fail; note "FAIL: no reconnect"; exit 1; }
note "badge green again after $t s"
"$ACT" "amp replugged: badge green" green-again || exit 1

old=$(pgrep -f 'octapro-engine' | head -1)
pkill -f 'dist/octapro-engine/octapro-engine'
sleep 1
new=""
for _ in $(seq 1 20); do new=$(pgrep -f 'dist/octapro-engine/octapro-engine' | head -1); [ -n "$new" ] && break; sleep 0.5; done
[ -n "$new" ] && [ "$new" != "$old" ] || { note "FAIL: engine not restarted"; exit 1; }
t=$(wait_badge "$GREEN" 15) || { "$ACT" "badge not green after engine restart" fail; note "FAIL: not green after restart"; exit 1; }
note "engine restarted (pid $old -> $new), badge green after $t s"
"$ACT" "engine killed and restarted: badge green" restarted || exit 1

python3 "$OCTAPRO_HOME/app/vm/wm_close.py" "$wid"
for _ in $(seq 1 15); do pgrep -f 'dist/octapro-engine/octapro-engine' >/dev/null || break; sleep 0.2; done
pgrep -f 'dist/octapro-engine/octapro-engine' >/dev/null && { ps -eo pid,ppid,stat,cmd | grep -E "octapro|Xvfb" | grep -v grep >"$RUN/ps-after-close.txt"; note "FAIL: engine still running 3 s after close"; kill "$APP" 2>/dev/null; exit 1; }
note "no engine process after window close"
"$ACT" "window closed: no engine process" closed || exit 1
