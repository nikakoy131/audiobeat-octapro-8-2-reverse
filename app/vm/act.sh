#!/usr/bin/env bash
# act.sh "<label>" <shot|-> -- <xdotool args...>      (runs INSIDE the guest)
# Marks the shim log with "### <label>", runs xdotool on :99 (if args given), waits
# ${WAIT:-1.0} s, screenshots the root window to $RUN/NN-<shot>.png (ImageMagick import) and
# records the step in $RUN/steps.jsonl. Use "-" as <shot> to skip the screenshot.
set -uo pipefail
label=$1; shot=$2; shift 2
[ "${1:-}" = "--" ] && shift
: "${RUN:?RUN not set}" "${DISPLAY:=:99}"
export DISPLAY
[ -f "$RUN/shim.log" ] && printf '### %s\n' "$label" | sudo -n tee -a "$RUN/shim.log" >/dev/null
ok=true; note=""
if [ $# -gt 0 ]; then
  if ! out=$(xdotool "$@" 2>&1); then ok=false; note=$out; fi
fi
sleep "${WAIT:-1.0}"
n=$(( $(cat "$RUN/steps.jsonl" 2>/dev/null | wc -l) + 1 ))
file=""
if [ "$shot" != "-" ]; then
  file=$(printf '%02d-%s.png' "$n" "$shot")
  import -window root "$RUN/$file" 2>/dev/null || { ok=false; note="screenshot failed"; file=""; }
fi
python3 - "$n" "$label" "$file" "$ok" "$note" >>"$RUN/steps.jsonl" <<'PY'
import json, sys
n, name, shot, ok, note = sys.argv[1:6]
print(json.dumps({"n": int(n), "name": name, "screenshot": shot or None,
                  "ok": ok == "true", "note": note}))
PY
[ "$ok" = true ]
