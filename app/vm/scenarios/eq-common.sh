# eq-common.sh — shared steps of the eq-web / eq-slint scenarios (sourced; runs INSIDE the guest).
# Contract: specs/001-desktop-app-foundation/contracts/vm-harness.md "Scenarios". All pixel
# coordinates come from geom.py (app/shared/layout.json); the shim's replay table has bands at
# 50 Hz (5), 100 Hz (8), 250 Hz (12) and 1600 Hz (20), all at 0 dB, Q 1.0, on every channel.
. "$OCTAPRO_HOME/app/vm/guest-lib.sh"
ENGINE=$OCTAPRO_HOME/app/engine/dist/octapro-engine/octapro-engine

xy() { python3 "$GEOM" "$@"; }

# drag_args <x0> <y0> <x1> <y1> : xdotool chain for press, interpolated moves, release.
# DRAG_STEPS / DRAG_SLEEP set the move count and pause (default 8 x 0.06 s; the metrics
# scenarios use 40 x 0.02 s so the pointer, not the harness, limits the frame rate).
drag_args() {
  local x0=$1 y0=$2 x1=$3 y1=$4 i n=${DRAG_STEPS:-8}
  printf '%s\n' mousemove "$x0" "$y0" sleep 0.15 mousedown 1 sleep 0.15
  for ((i = 1; i <= n; i++)); do
    printf '%s\n' mousemove "$(( x0 + (x1 - x0) * i / n ))" "$(( y0 + (y1 - y0) * i / n ))" sleep "${DRAG_SLEEP:-0.06}"
  done
  printf '%s\n' sleep 0.15 mouseup 1
}

drag_band() { # label shot freq gain freq2 gain2
  read -r x0 y0 < <(xy point --freq "$3" --gain "$4")
  read -r x1 y1 < <(xy point --freq "$5" --gain "$6")
  mapfile -t args < <(drag_args "$x0" "$y0" "$x1" "$y1")
  WAIT=1.5 "$ACT" "$1" "$2" -- "${args[@]}"
}

launch_and_wait() { # command... ; waits for window and green badge, then CH1 to be drawn
  "$@" >"$RUN/app.log" 2>&1 &
  APP=$!
  wid=$(wait_window 'OctaPro \(prototype' 20) || { note "FAIL: no window"; return 1; }
  xdotool windowmove "$wid" 0 0 2>/dev/null
  xdotool windowfocus "$wid" 2>/dev/null # no window manager: give the toolkit keyboard focus
  wait_badge "$GREEN" 10 >/dev/null || { "$ACT" "badge not green" fail; note "FAIL: badge not green"; return 1; }
  sleep 1.5
  # Slint/winit without a window manager drops the first button press; spend it on an inert spot.
  xdotool mousemove 1200 700 sleep 0.2 mousedown 1 sleep 0.1 mouseup 1 sleep 0.3
}

eq_steps() {
  "$ACT" "open: CH1 graph drawn" open || return 1
  # CH1 of the shim has a 4 kHz LR24 high-pass (-6 dB there) and band 24 at -2.1 dB, so the
  # drawn curve must sit near -9 dB at 4 kHz (about -6 dB if the bands were ignored).
  if d=$(python3 "$OCTAPRO_HOME/app/vm/curvecheck.py" "$RUN"/*-open.png --freq 4000 --db -9 --tol-db 1.5); then
    note "curve at 4 kHz on CH1 reads $d dB (bands 23-25 included)"
  else
    note "FAIL: curve at 4 kHz on CH1 reads $d dB, expected about -9"
    return 1
  fi

  read -r px py < <(xy point --freq 250 --gain 0)
  "$ACT" "select band 12" select12 -- mousemove "$px" "$py" sleep 0.15 mousedown 1 sleep 0.1 mouseup 1 || return 1

  drag_band "drag band 12 up 3 dB" drag12 250 0 250 3 || return 1

  # band 20: 1600 Hz -> one third of an octave to the right (2016 Hz)
  drag_band "drag band 20 right 1/3 octave" drag20 1600 0 2016 0 || return 1

  read -r px py < <(xy point --freq 50 --gain 0)
  "$ACT" "select band 5" select5 -- mousemove "$px" "$py" sleep 0.15 mousedown 1 sleep 0.1 mouseup 1 || return 1
  "$ACT" "wheel x3 on band 5 (Q up)" wheel5 -- mousemove "$px" "$py" sleep 0.15 click 4 sleep 0.3 click 4 sleep 0.3 click 4 || return 1

  read -r gx gy < <(xy field gain)
  "$ACT" "type gain -4.5 into the readout" typegain -- mousemove "$gx" "$gy" sleep 0.15 click --repeat 3 --delay 80 1 \
    key ctrl+a type --delay 60 -- "$(printf -- '-4.5\r')" || return 1

  read -r cx cy < <(xy channel 5)
  "$ACT" "switch to CH5" ch5 -- mousemove "$cx" "$cy" sleep 0.15 mousedown 1 sleep 0.1 mouseup 1 || return 1
  sleep 1.0

  drag_band "drag CH5 band 8 down 6 dB" drag8 100 0 100 -6 || return 1

  # The curve must follow the edit: CH5 passes 250 Hz, so dragging band 12 (250 Hz) up 3 dB
  # raises the drawn curve there by about 3 dB. (CH1 cannot show this: its 4 kHz high-pass puts
  # 250 Hz far below the plot, where only the 0 dB line, which has the curve's colour, is seen.)
  drag_band "drag CH5 band 12 up 3 dB" drag12ch5 250 0 250 3 || return 1
  local before after
  before=$(ls "$RUN"/*-drag8.png | head -1); after=$(ls "$RUN"/*-drag12ch5.png | head -1)
  if d=$(python3 "$OCTAPRO_HOME/app/vm/curvecheck.py" "$after" --before "$before" --freq 250 --by 2.9 --tol-db 1.0); then
    note "curve at 250 Hz moved by $d dB after the +3 dB drag"
  else
    note "FAIL: curve at 250 Hz moved by $d dB, expected about +2.9"
    return 1
  fi
}
