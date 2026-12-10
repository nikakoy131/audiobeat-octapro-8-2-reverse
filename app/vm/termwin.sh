#!/usr/bin/env bash
# termwin.sh <title> -- <command...>     (runs INSIDE the guest)
# The guest has no terminal emulator and we install none: run the command, capture its
# output and show it as a text window (ImageMagick display) so the screenshot shows the run.
# Prints the command's exit status in the window; the window stays until killed
# (pid in $RUN/termwin.pid).
set -uo pipefail
title=$1; shift; [ "${1:-}" = "--" ] && shift
: "${RUN:?RUN not set}" "${DISPLAY:=:99}"
export DISPLAY
out=$(mktemp "$RUN/termwin.XXXXXX.txt")
{ printf '$ %s\n' "$*"; "$@" 2>&1; printf '\n[exit status %s]\n' "$?"; } >"$out" 2>&1
[ -f "$RUN/termwin.pid" ] && kill "$(cat "$RUN/termwin.pid")" 2>/dev/null
convert -background '#101418' -fill '#d8dde2' -font DejaVu-Sans-Mono -pointsize 13 \
  -bordercolor '#101418' -border 12 "label:$(cat "$out")" "$out.png"
display -title "$title" -geometry +10+10 "$out.png" >/dev/null 2>&1 &
echo $! >"$RUN/termwin.pid"
sleep 1.5
