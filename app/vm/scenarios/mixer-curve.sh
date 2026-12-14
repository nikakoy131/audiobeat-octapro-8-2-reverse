#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 004 FR-008: the HPF curve follows the original's drawing model (research.md section 7).
# CH1 seed: HPF 4000 Hz LR 24 dB and bands 23-25 at -0.6/-2.1/-1.0 dB. Expected curve levels come from
# octapro.protocol.response (the same model the golden file pins): LR 24 -4.6 dB at 6 kHz; after
# slope 48 dB: -7.8 dB at 6 kHz and -2.7 dB at 8 kHz (the plot ends at -12 dB; all 31 bands of the seed) (the steepness grows linearly with the slope).
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"
CURVE=$OCTAPRO_HOME/app/vm/curvecheck.py

check() { # <png-glob> <freq> <db>
  if d=$(python3 "$CURVE" $1 --freq "$2" --db "$3" --tol-db 1.5 --color '#f2c230'); then
    note "curve at $2 Hz reads $d dB (expected about $3)"
  else
    note "FAIL: curve at $2 Hz reads $d dB, expected about $3"; return 1
  fi
}

launch_app || exit 1
"$ACT" "open: CH1 HPF 24 dB LR" open || exit 1
check "$RUN/*-open.png" 6000 -4.6 || exit 1
pick "HPF slope 48 dB" hpf48 hpf_slope 7 || exit 1
check "$RUN/*-hpf48.png" 8000 -2.7 || exit 1
check "$RUN/*-hpf48.png" 6000 -7.8 || exit 1
pick "HPF slope 6 dB" hpf6 hpf_slope 0 || exit 1
click "HPF type next (Bessel)" hpf6-bessel hpf_type_next || exit 1
close_app
note "curve scenario finished"
