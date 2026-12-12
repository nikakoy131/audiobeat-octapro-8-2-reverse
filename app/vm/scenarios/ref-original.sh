#!/usr/bin/env bash
# target: original-app
# Local-only UI reference: run the ORIGINAL vendor app under wine against the emulated amp and
# walk app/vm/ref/walk.json (clicks, key presses; every state-changing dialog is cancelled).
# Screenshots land in app/vm/out/ui-reference/<run_id>/ and are never committed.
set -u
export WINEPREFIX=${OCTAPRO_VM_WINEPREFIX:-$HOME/.wine} WINEARCH=win32 WINEDEBUG=-all
wineserver -k 2>/dev/null; sleep 1
LAB=${OCTAPRO_VM_LAB:-$HOME/lab}
APP=${OCTAPRO_VM_VENDOR_APP:-$(ls "$LAB"/Audiobeat*.exe "$LAB"/*.exe 2>/dev/null | head -1)}
[ -n "$APP" ] || { echo "original app not found in $LAB" >&2; exit 1; }
(cd "$LAB" && wine "$APP" >"$RUN/wine.log" 2>&1 </dev/null &)
# wait for the window (up to 60 s)
for _ in $(seq 1 60); do
  xdotool search --onlyvisible --class . >/dev/null 2>&1 && \
    [ "$(xdotool search --onlyvisible --name . 2>/dev/null | wc -l)" -gt 0 ] && break
  sleep 1
done
sleep "${APP_SETTLE:-15}"
"$ACT" "app window" launch || true
python3 "$OCTAPRO_HOME/app/vm/walk.py" render "$OCTAPRO_HOME/app/vm/ref/walk.json" "$ACT" >"$RUN/walk.sh"
rc=0
while IFS= read -r line; do
  bash -c "$line" || rc=1
done <"$RUN/walk.sh"
exit $rc
